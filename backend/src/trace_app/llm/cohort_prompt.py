"""Builds the cohort pass's request for one exercise (spec §4.5, pass 2) from its versioned
prompt (`prompts/cohort_v2.md`): the exercise as pass 1 got it, then every graded answer as
text (what the student wrote, by the grading call's transcription, and its points per
criterion), named only by its pseudonym. No pictures of the answers: the cohort pass compares
grades, it doesn't read handwriting again.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from trace_app.domain.points import points_text
from trace_app.llm.backend import AiRequest, Block, TextBlock
from trace_app.llm.prompting import (
    LANGUAGE_NAMES,
    ExerciseForGrading,
    exercise_blocks,
    prompt_parts,
)
from trace_app.llm.schema import cohort_schema

PROMPT_VERSION: Final[str] = "cohort_v2"
PURPOSE: Final[str] = "cohort"


@dataclass(frozen=True)
class CriterionPoints:
    criterion_id: str
    points: Decimal
    max_points: Decimal
    comment: str


@dataclass(frozen=True)
class GradedAnswer:
    """One answer as pass 1 graded it."""

    pseudonym: str
    transcription: str
    points: Decimal
    breakdown: Sequence[CriterionPoints]


def cohort_request(
    exercise: ExerciseForGrading, answers: Sequence[GradedAnswer], problems: Sequence[str] = ()
) -> AiRequest:
    """The request for the exercise's cohort pass; with the `problems` of a rejected first
    result, the second attempt."""
    parts = prompt_parts(PROMPT_VERSION)
    texts: str = "\n\n".join(_answer_text(answer) for answer in answers)
    blocks: list[Block] = [
        *exercise_blocks(exercise, version=PROMPT_VERSION),
        TextBlock(parts["answers"].substitute(count=len(answers), answers=texts)),
    ]
    if problems:
        note: str = "\n".join(f"- {problem}" for problem in problems)
        blocks.append(TextBlock(parts["retry"].substitute(problems=note)))
    return AiRequest(
        purpose=PURPOSE,
        prompt_version=PROMPT_VERSION,
        system=parts["system"].substitute(language=LANGUAGE_NAMES[exercise.language]),
        blocks=tuple(blocks),
        schema=cohort_schema(),
        attempt=2 if problems else 1,
        material={
            "answers": [{"pseudonym": a.pseudonym, "points": float(a.points)} for a in answers],
            "point_step": float(exercise.point_step),
            "language": exercise.language,
        },
    )


def _answer_text(answer: GradedAnswer) -> str:
    lines: list[str] = [
        f"- [{item.criterion_id}] {points_text(item.points)} of {points_text(item.max_points)}"
        + (f": {item.comment.strip()}" if item.comment.strip() else "")
        for item in answer.breakdown
    ]
    transcription: str = answer.transcription.strip() or "(nothing transcribed)"
    return prompt_parts(PROMPT_VERSION)["answer"].substitute(
        pseudonym=answer.pseudonym,
        points=points_text(answer.points),
        fence=_fence(transcription),
        transcription=transcription,
        breakdown="\n".join(lines) or "(no criteria)",
    )


def _fence(text: str) -> str:
    """A code fence longer than any run of backticks in the text, so a student's own fence
    (in code) can't end it."""
    longest: int = max((len(run) for run in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)
