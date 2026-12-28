"""What the AI returns in pass 2 of the exam import (spec §4.1), one call per exercise, and the
checks on it.

The AI drafts the rubric (from the marking scheme in the material where there is one, word for
word, else its own), writes a sample solution where none is given, and checks what is given:
the task, a given solution, a given marking scheme. Given material is never changed: what the
AI finds becomes a note, with its fix to apply.

A result that doesn't fit, or a rubric of the AI's own with problems, is sent back once with
the problems. The second result is used if it fits, even if its own rubric still has problems:
the rubric editor shows them, and the teacher fixes them before confirming.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trace_app.domain.exam_settings import Language
from trace_app.domain.json import JSONValue
from trace_app.domain.rubric import (
    FOLLOW_ON_DEFAULT,
    Criterion,
    Level,
    Mistake,
    Problem,
    Rubric,
    problems,
)

type NoteAbout = Literal["task", "solution", "rubric"]


class _Output(BaseModel):
    model_config = ConfigDict(extra="ignore")


class DraftLevel(_Output):
    points: Decimal
    when: str = ""


class DraftCriterion(_Output):
    id: str
    description: str = ""
    max_points: Decimal
    levels: list[DraftLevel] = Field(default=[], max_length=20)


class DraftMistake(_Output):
    description: str = ""
    criterion: str
    deduction: Decimal


class DraftRubric(_Output):
    criteria: list[DraftCriterion] = Field(default=[], max_length=50)
    accepted_alternatives: list[str] = Field(default=[], max_length=50)
    common_mistakes: list[DraftMistake] = Field(default=[], max_length=50)
    notes: str = ""

    def rubric(self, language: Language) -> Rubric:
        """As TRACE's rubric, with the usual rule for follow-on errors (editable)."""
        return Rubric(
            criteria=[
                Criterion(
                    id=c.id,
                    description=c.description.strip(),
                    max_points=c.max_points,
                    levels=[Level(points=lv.points, when=lv.when.strip()) for lv in c.levels],
                )
                for c in self.criteria
            ],
            accepted_alternatives=[a.strip() for a in self.accepted_alternatives if a.strip()],
            common_mistakes=[
                Mistake(
                    description=m.description.strip(), criterion=m.criterion, deduction=m.deduction
                )
                for m in self.common_mistakes
            ],
            follow_on_errors=FOLLOW_ON_DEFAULT[language],
            notes=self.notes.strip(),
        )


class DraftOutput(_Output):
    sample_solution: str = ""
    """Written by the AI where none is given; empty otherwise."""
    solution_findings: str = ""
    """What is wrong with the given solution; empty if nothing (or none was given)."""
    corrected_solution: str = ""
    """The given solution corrected, whole; empty if it needs no correction."""
    rubric: DraftRubric
    """From the given marking scheme, word for word, or the AI's own."""
    rubric_findings: str = ""
    """What is wrong with the given marking scheme; empty if nothing (or none was given)."""
    corrected_rubric: DraftRubric = DraftRubric()
    """The given marking scheme corrected, whole; no criteria if it needs no correction."""
    task_findings: str = ""
    """What is wrong or unclear in the task; empty if nothing."""
    corrected_task: str = ""
    """The task reworded, whole; empty if it needs no correction."""


@dataclass(frozen=True)
class DraftNote:
    about: NoteAbout
    text: str
    solution: str | None = None
    """The suggested sample solution, whole."""
    rubric: Rubric | None = None
    """The suggested rubric, whole."""
    task: str | None = None
    """The suggested task, whole."""


@dataclass(frozen=True)
class Draft:
    rubric: Rubric
    sample_solution: str | None
    """Written by the AI; None if one was given."""
    notes: list[DraftNote] = field(default_factory=list)


@dataclass(frozen=True)
class CheckedDraft:
    draft: Draft | None
    """None if the result can't be used."""
    problems: tuple[str, ...] = ()
    """In English, for the AI's second attempt; with a usable draft, those of its own rubric."""


@dataclass(frozen=True)
class Given:
    """What the exercise brings to pass 2."""

    max_points: Decimal
    point_step: Decimal
    language: Language
    solution: bool
    """A sample solution is given (printed in the material or typed by the teacher)."""
    marking_scheme: bool
    """A marking scheme was printed in the material."""


def check_draft(raw: JSONValue, given: Given) -> CheckedDraft:
    try:
        output: DraftOutput = DraftOutput.model_validate(obj=raw)
        rubric: Rubric = output.rubric.rubric(given.language)
    except ValidationError as error:
        return CheckedDraft(draft=None, problems=(_schema_problem(error),))
    found: list[str] = []
    if not rubric.criteria:
        found.append("The rubric has no criteria")
    if not given.solution and not output.sample_solution.strip():
        found.append("sample_solution is empty, but no sample solution was given: write one")
    if found:
        return CheckedDraft(draft=None, problems=tuple(found))
    draft = Draft(
        rubric=rubric,
        sample_solution=None if given.solution else output.sample_solution.strip(),
        notes=_notes(output, given),
    )
    if given.marking_scheme:  # its problems are the teacher's, named in the findings
        return CheckedDraft(draft=draft)
    own: list[Problem] = problems(rubric, given.max_points, given.point_step)
    return CheckedDraft(draft=draft, problems=tuple(describe(p, given) for p in own[:10]))


def _notes(output: DraftOutput, given: Given) -> list[DraftNote]:
    notes: list[DraftNote] = []
    if output.task_findings.strip():
        corrected_task: str = output.corrected_task.strip()
        notes.append(
            DraftNote(about="task", text=output.task_findings.strip(), task=corrected_task or None)
        )
    if given.solution and output.solution_findings.strip():
        corrected: str = output.corrected_solution.strip()
        notes.append(
            DraftNote(
                about="solution", text=output.solution_findings.strip(), solution=corrected or None
            )
        )
    if given.marking_scheme and output.rubric_findings.strip():
        notes.append(
            DraftNote(
                about="rubric",
                text=output.rubric_findings.strip(),
                rubric=_corrected(output.corrected_rubric, given),
            )
        )
    return notes


def _corrected(draft: DraftRubric, given: Given) -> Rubric | None:
    """The suggested rubric if it can be confirmed as it is; else none (the note stays)."""
    if not draft.criteria:
        return None
    try:
        rubric: Rubric = draft.rubric(given.language)
    except ValidationError:
        return None
    return None if problems(rubric, given.max_points, given.point_step) else rubric


def describe(problem: Problem, given: Given) -> str:
    """A rubric problem in English, for the AI."""
    where: str = "" if problem.criterion is None else f"criterion {problem.criterion}: "
    match problem.code:
        case "points_dont_add_up":
            return f"The criteria add up to {problem.points} points, not {given.max_points}"
        case "criterion_off_step" | "level_off_step" | "mistake_off_step":
            return f"{where}points must be multiples of {given.point_step}"
        case _:
            return f"{where}{problem.code.replace('_', ' ')}"


def _schema_problem(error: ValidationError) -> str:
    where: str = "; ".join(
        f"{'.'.join(str(part) for part in e['loc']) or 'result'}: {e['msg']}"
        for e in error.errors()[:5]
    )
    return f"The result doesn't fit the schema: {where}"
