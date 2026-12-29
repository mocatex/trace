"""What the AI returns for one answer (pass 1, spec §7.3), and the checks against the rubric
(spec §7.4).

The backend's JSON schema already fixes the shape; these checks catch what a schema can't:
every criterion exactly once, points within the criterion's maximum and on the point step,
the total equal to the breakdown's sum, and the pseudonym that was sent. A result that fails is
sent back once with the problems; if it fails again, the answer is graded by hand.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trace_app.domain.json import JSONValue
from trace_app.domain.points import fits_step, points_text
from trace_app.domain.rubric import Rubric

AiFlagType = Literal["unreadable", "ambiguous", "off_rubric", "blank"]
"""What the AI may point out about an answer (spec §7.1): handwriting it can't read, an answer
that can be read in more than one way, a solution path the rubric doesn't cover, nothing
written. Flagged answers are always reviewed by the teacher."""

AI_FLAG_TYPES: tuple[AiFlagType, ...] = ("unreadable", "ambiguous", "off_rubric", "blank")


class _Output(BaseModel):
    model_config = ConfigDict(extra="ignore")


class AiFlag(_Output):
    type: AiFlagType
    reason: str = ""
    region_hint: str = ""
    """Where in the answer, e.g. "lower half"."""


class BreakdownItem(_Output):
    criterion_id: str
    points: Decimal
    comment: str = ""
    """Why these points, for the student; may be empty where full points say it all."""


class GradeOutput(_Output):
    """The AI's grade of one answer, as it returned it."""

    pseudonym: str
    transcription: str
    """The answer as the AI read it, mistakes included: the teacher sees it next to the
    picture, which makes misreadings visible."""
    breakdown: list[BreakdownItem] = Field(max_length=100)
    points: Decimal
    feedback: str
    flags: list[AiFlag] = Field(default=[], max_length=20)


ProblemCode = Literal[
    "invalid_shape",
    "wrong_pseudonym",
    "unknown_criterion",
    "duplicate_criterion",
    "missing_criterion",
    "points_negative",
    "points_above_max",
    "points_off_step",
    "sum_mismatch",
]


@dataclass(frozen=True)
class GradeProblem:
    code: ProblemCode
    message: str
    """In English, for the AI (sent back with the retry) and the logs."""


@dataclass(frozen=True)
class Checked:
    """A result that passed every check, or the problems of one that didn't."""

    output: GradeOutput | None
    problems: list[GradeProblem]


def check_grade(raw: JSONValue, rubric: Rubric, point_step: Decimal, pseudonym: str) -> Checked:
    """`raw` (the backend's structured output) against the rubric and the request."""
    try:
        output: GradeOutput = GradeOutput.model_validate(obj=raw)
    except ValidationError as error:
        where: str = "; ".join(
            f"{'.'.join(str(part) for part in e['loc']) or 'result'}: {e['msg']}"
            for e in error.errors()[:5]
        )
        return Checked(
            output=None,
            problems=[GradeProblem("invalid_shape", f"The result doesn't fit the schema: {where}")],
        )
    problems: list[GradeProblem] = _problems(output, rubric, point_step, pseudonym)
    return Checked(output=None if problems else output, problems=problems)


def _problems(
    output: GradeOutput, rubric: Rubric, point_step: Decimal, pseudonym: str
) -> list[GradeProblem]:
    problems: list[GradeProblem] = []
    if output.pseudonym != pseudonym:
        problems.append(
            GradeProblem(
                "wrong_pseudonym",
                f"The pseudonym must be exactly {pseudonym!r}, not {output.pseudonym!r}",
            )
        )
    maxima: dict[str, Decimal] = {c.id: c.max_points for c in rubric.criteria}
    counts: Counter[str] = Counter(item.criterion_id for item in output.breakdown)
    for criterion_id, count in counts.items():
        if criterion_id not in maxima:
            problems.append(
                GradeProblem("unknown_criterion", f"There is no criterion {criterion_id!r}")
            )
        elif count > 1:
            problems.append(
                GradeProblem(
                    "duplicate_criterion", f"Criterion {criterion_id!r} appears {count} times"
                )
            )
    problems += [
        GradeProblem("missing_criterion", f"Criterion {c!r} is missing from the breakdown")
        for c in maxima
        if c not in counts
    ]
    for item in output.breakdown:
        problems += _points_problems(item, maxima.get(item.criterion_id), point_step)
    total: Decimal = sum((item.points for item in output.breakdown), Decimal(0))
    if output.points != total:
        problems.append(
            GradeProblem(
                "sum_mismatch",
                f"`points` is {points_text(output.points)}, but the breakdown adds up to "
                f"{points_text(total)}",
            )
        )
    return problems


def _points_problems(
    item: BreakdownItem, maximum: Decimal | None, point_step: Decimal
) -> list[GradeProblem]:
    name: str = repr(item.criterion_id)
    if item.points < 0:
        return [GradeProblem("points_negative", f"Criterion {name}: points can't be negative")]
    problems: list[GradeProblem] = []
    if maximum is not None and item.points > maximum:
        problems.append(
            GradeProblem(
                "points_above_max",
                f"Criterion {name}: {points_text(item.points)} points, but at most "
                f"{points_text(maximum)}",
            )
        )
    if not fits_step(item.points, point_step):
        problems.append(
            GradeProblem(
                "points_off_step",
                f"Criterion {name}: {points_text(item.points)} points is not a multiple of "
                f"{points_text(point_step)}",
            )
        )
    return problems


def problems_note(problems: Sequence[GradeProblem]) -> str:
    """The problems as a list for the AI's second attempt."""
    return "\n".join(f"- {problem.message}" for problem in problems)


def points_problems(rubric: Rubric, point_step: Decimal, points: dict[str, Decimal]) -> list[str]:
    """What's wrong with the teacher's points per criterion (by criterion id); [] if they fit
    the rubric: every criterion once, from 0 to its maximum, in the point step."""
    problems: list[str] = []
    known: set[str] = {c.id for c in rubric.criteria}
    problems += [f"There is no criterion {c!r}" for c in points if c not in known]
    for criterion in rubric.criteria:
        given: Decimal | None = points.get(criterion.id)
        if given is None:
            problems.append(f"Criterion {criterion.id!r} has no points")
        elif not Decimal(0) <= given <= criterion.max_points:
            problems.append(
                f"Criterion {criterion.id!r}: {points_text(given)} isn't between 0 and "
                f"{points_text(criterion.max_points)}"
            )
        elif not fits_step(given, point_step):
            problems.append(
                f"Criterion {criterion.id!r}: {points_text(given)} isn't a multiple of "
                f"{points_text(point_step)}"
            )
    return problems
