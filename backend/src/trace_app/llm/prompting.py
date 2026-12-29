"""Builds the grading request for one answer from the versioned prompt (`prompts/`).

The prompt file has its parts: the system prompt, the exercise (task, sample solution, rubric),
the calibration examples (if the teacher graded some), the answer and the note for a second
attempt. The examples belong to the exercise's part of the request: the same in every call of
the exercise, so they are cached with it. Figures the task or the sample solution place with
`![…](figure:name)` go in as pictures right where they're placed. Changing the prompt file or the
way it's put together needs a new `PROMPT_VERSION` (a new file), so every stored call says which
prompt it got.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from importlib import resources
from string import Template
from typing import Final

from trace_app.domain.exam_settings import Address, Language
from trace_app.domain.grading import GradeProblem, problems_note
from trace_app.domain.points import points_text
from trace_app.domain.rubric import Rubric
from trace_app.llm.backend import Block, GradeRequest, ImageBlock, TextBlock
from trace_app.llm.schema import grade_schema

PROMPT_VERSION: Final[str] = "grade_v3"

_FIGURE: Final[re.Pattern[str]] = re.compile(
    r"!\[([^\]]*)\]\(<?figure:([a-z0-9][a-z0-9_-]*)>?\)", flags=re.IGNORECASE
)
LANGUAGE_NAMES: Final[dict[Language, str]] = {"de": "German", "en": "English"}


@dataclass(frozen=True)
class Figure:
    media_type: str
    data: bytes


@dataclass(frozen=True)
class ExampleForGrading:
    """A calibration example: an answer the teacher graded by hand."""

    pictures: Sequence[bytes]
    """PNG, as the AI gets the answers."""
    points: Sequence[tuple[str, Decimal]]
    """Per criterion (by id), in the rubric's order."""
    comment: str


@dataclass(frozen=True)
class ExerciseForGrading:
    """What the AI gets to know about an exercise: the same for each of its answers."""

    label: str
    title: str | None
    task: str
    """Markdown; figures that no text places are added at its end."""
    sample_solution: str
    max_points: Decimal
    point_step: Decimal
    rubric: Rubric
    figures: Mapping[str, Figure]
    """By name, as the texts place them."""
    language: Language
    address: Address
    examples: Sequence[ExampleForGrading] = ()
    """Calibration examples, if the teacher graded some (only for pass 1)."""


@dataclass(frozen=True)
class AnswerForGrading:
    pseudonym: str
    pictures: Sequence[bytes]
    """PNG, in order: one per region of the answer (more than one when it continues)."""
    note: str | None = None
    """The teacher's note about this answer (re-run with context), after its pictures."""


@cache
def prompt_parts(version: str) -> dict[str, Template]:
    """The prompt file's parts by name: each starts with a line `<!-- name -->`."""
    text: str = resources.files("trace_app.llm.prompts").joinpath(f"{version}.md").read_text()
    markers: list[re.Match[str]] = list(re.finditer(r"^<!-- (\w+) -->\n", text, re.MULTILINE))
    ends: list[int] = [marker.start() for marker in markers[1:]] + [len(text)]
    return {
        str(marker.group(1)): Template(text[marker.end() : end].strip())
        for marker, end in zip(markers, ends, strict=True)
    }


def system_prompt(language: Language, address: Address) -> str:
    return prompt_parts(PROMPT_VERSION)["system"].substitute(
        language=LANGUAGE_NAMES[language], address=_address(language, address)
    )


def _address(language: Language, address: Address) -> str:
    if language == "en":
        return 'as "you"'
    return 'formally, with "Sie"' if address == "sie" else 'informally, with "du"'


def exercise_blocks(exercise: ExerciseForGrading, version: str = PROMPT_VERSION) -> list[Block]:
    """The exercise as the AI reads it: text, with each placed figure as a picture. `version`:
    the prompt file whose `exercise` part to fill in."""
    title: str = (exercise.title or "").strip()
    label: str = exercise.label + (f": {title}" if title else "")
    text: str = prompt_parts(version)["exercise"].substitute(
        label=label,
        max_points=points_text(exercise.max_points),
        point_step=points_text(exercise.point_step),
        task=exercise.task.strip() or "(none)",
        sample_solution=exercise.sample_solution.strip() or "(none)",
        rubric=rubric_text(exercise.rubric),
    )
    return _joined(
        _with_figures(text, exercise.figures) + example_blocks(exercise, version=version)
    )


def example_blocks(exercise: ExerciseForGrading, version: str = PROMPT_VERSION) -> list[Block]:
    """The calibration examples, each with the teacher's points per criterion, the comment
    and the answer's pictures; nothing without examples."""
    if not exercise.examples:
        return []
    parts: dict[str, Template] = prompt_parts(version)
    blocks: list[Block] = [
        TextBlock(
            "\n"
            + parts["calibration"].substitute(
                count="1 example"
                if len(exercise.examples) == 1
                else f"{len(exercise.examples)} examples"
            )
        )
    ]
    maxima: dict[str, Decimal] = {c.id: c.max_points for c in exercise.rubric.criteria}
    for n, example in enumerate(exercise.examples, start=1):
        total: Decimal = sum((points for _, points in example.points), Decimal(0))
        breakdown: str = "\n".join(
            f"- [{criterion}] {points_text(points)} of {points_text(maxima.get(criterion, points))}"
            for criterion, points in example.points
        )
        comment: str = example.comment.strip()
        count: int = len(example.pictures)
        blocks.append(
            TextBlock(
                "\n"
                + parts["example"].substitute(
                    n=n,
                    points=points_text(total),
                    max_points=points_text(exercise.max_points),
                    breakdown=breakdown,
                    comment=f"\nThe teacher's note: {comment}\n" if comment else "",
                    pictures="1 picture" if count == 1 else f"{count} pictures in order",
                )
            )
        )
        blocks += [ImageBlock(media_type="image/png", data=picture) for picture in example.pictures]
    return blocks


def _with_figures(text: str, figures: Mapping[str, Figure]) -> list[Block]:
    """The text split at each placed figure, the figure's picture in between. A figure placed
    twice is sent once; a name without a figure stays as text."""
    blocks: list[Block] = []
    sent: set[str] = set()
    start: int = 0
    for match in _FIGURE.finditer(text):
        name: str = str(match.group(2)).lower()
        figure: Figure | None = figures.get(name)
        if figure is None:
            continue
        caption: str = str(match.group(1)).strip()
        label: str = f'[Figure "{name}"' + (f": {caption}" if caption else "")
        if name in sent:
            blocks.append(TextBlock(text[start : match.start()] + label + ", shown above]"))
        else:
            blocks.append(TextBlock(text[start : match.start()] + label + "]"))
            blocks.append(ImageBlock(media_type=figure.media_type, data=figure.data))
            sent.add(name)
        start = match.end()
    blocks.append(TextBlock(text[start:]))
    return _joined(blocks)


def _joined(blocks: list[Block]) -> list[Block]:
    """Neighbouring texts as one, empty ones left out."""
    joined: list[Block] = []
    for block in blocks:
        match block, joined[-1] if joined else None:
            case TextBlock(text=""), _:
                continue
            case TextBlock(text=text), TextBlock(text=before):
                joined[-1] = TextBlock(before + text)
            case _:
                joined.append(block)
    return joined


def rubric_text(rubric: Rubric) -> str:
    """The rubric in plain words, each criterion with its id (the breakdown refers to it)."""
    lines: list[str] = ["Criteria (grade each one; the breakdown names it by its id):"]
    for criterion in rubric.criteria:
        lines.append(
            f"- [{criterion.id}] {criterion.description} (at most {_points(criterion.max_points)})"
        )
        lines += [f"  - {_points(level.points)}: {level.when}" for level in criterion.levels]
    if rubric.accepted_alternatives:
        lines += ["", "Accepted alternatives (equally valid):"]
        lines += [f"- {alternative}" for alternative in rubric.accepted_alternatives]
    if rubric.common_mistakes:
        lines += ["", "Common mistakes:"]
        lines += [
            f"- {mistake.description} (deduct {_points(mistake.deduction)} "
            f"from [{mistake.criterion}])"
            for mistake in rubric.common_mistakes
        ]
    if rubric.follow_on_errors.strip():
        lines += ["", f"Follow-on errors: {rubric.follow_on_errors.strip()}"]
    if rubric.notes.strip():
        lines += ["", f"Notes: {rubric.notes.strip()}"]
    if rubric.clarification.strip():
        lines += [
            "",
            "Clarification by the teacher, added after seeing the class's answers. Where it "
            "differs from anything above (or from the points of a calibration example), the "
            f"clarification counts: {rubric.clarification.strip()}",
        ]
    return "\n".join(lines)


def _points(points: Decimal) -> str:
    return f"{points_text(points)} {'point' if points == 1 else 'points'}"


def answer_blocks(answer: AnswerForGrading, problems: Sequence[GradeProblem] = ()) -> list[Block]:
    """The answer, named by its pseudonym; after a rejected result, what was wrong with it."""
    count: int = len(answer.pictures)
    blocks: list[Block] = [
        TextBlock(
            prompt_parts(PROMPT_VERSION)["answer"].substitute(
                pseudonym=answer.pseudonym,
                pictures="1 picture" if count == 1 else f"{count} pictures in order",
            )
        ),
        *(ImageBlock(media_type="image/png", data=picture) for picture in answer.pictures),
    ]
    if answer.note is not None:
        blocks.append(TextBlock(prompt_parts(PROMPT_VERSION)["note"].substitute(note=answer.note)))
    if problems:
        blocks.append(
            TextBlock(
                prompt_parts(PROMPT_VERSION)["retry"].substitute(problems=problems_note(problems))
            )
        )
    return blocks


def grade_request(
    exercise: ExerciseForGrading,
    answer: AnswerForGrading,
    problems: Sequence[GradeProblem] = (),
) -> GradeRequest:
    """Pass 1 for one answer; with the `problems` of a rejected first result, the second
    attempt."""
    return GradeRequest(
        prompt_version=PROMPT_VERSION,
        system=system_prompt(exercise.language, exercise.address),
        exercise=tuple(exercise_blocks(exercise)),
        answer=tuple(answer_blocks(answer, problems)),
        schema=grade_schema(exercise.rubric),
        pseudonym=answer.pseudonym,
        attempt=2 if problems else 1,
        rubric=exercise.rubric,
        point_step=exercise.point_step,
        language=exercise.language,
    )
