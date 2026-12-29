"""The review set (spec §4.6): the answers the teacher must check before the reports go out.

Every flagged answer (also blank ones and those without a usable result), every answer a
consistency warning names, every answer of a variant only a few students wrote (nothing to
compare them with, e.g. a late exam), and a random sample of the rest. The sample shows how far
the AI can be trusted where it saw no problem itself.

The sample is spread over the exercises: they take turns, in a random order, so a problem in
one exercise is more likely to show. It only depends on the exam's stored seed and the answers,
so it can be computed again at any time. When a few answers change (graded again, now with a
flag), it stays the same but for those: an answer checked already doesn't make way for another.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal

type ReviewReason = Literal["flag", "consistency", "few_answers", "sample"]
type ReviewState = Literal["open", "approved", "overridden"]
"""Not checked yet; the latest AI grade approved; the teacher's own points."""
type OverrideReason = Literal["misread", "too_strict", "too_generous", "rubric_unclear", "other"]
"""Why the teacher changed the AI's points."""

SEEDS: Final[int] = 2**31
"""An exam's seed is a random number below this."""


@dataclass(frozen=True)
class AnswerToReview:
    """What the review set needs to know about an answer with a result."""

    sheet_id: int
    exercise_id: int
    flagged: bool
    warned: bool
    """A consistency warning names it."""
    few: bool = False
    """Its variant has too few answers to compare them."""


def review_set(
    answers: Sequence[AnswerToReview], sample_percent: int, seed: int
) -> dict[int, ReviewReason]:
    """The answers to check (by sheet id, in the order given) and why. An answer that is both
    flagged and named in a warning counts as flagged."""
    rest: list[AnswerToReview] = [a for a in answers if not (a.flagged or a.warned or a.few)]
    sample: set[int] = _sample(rest, sample_size(len(rest), sample_percent), seed)
    found: dict[int, ReviewReason] = {}
    for answer in answers:
        if answer.flagged:
            found[answer.sheet_id] = "flag"
        elif answer.warned:
            found[answer.sheet_id] = "consistency"
        elif answer.few:
            found[answer.sheet_id] = "few_answers"
        elif answer.sheet_id in sample:
            found[answer.sheet_id] = "sample"
    return found


def sample_size(answers: int, percent: int) -> int:
    """`percent` of the answers, rounded up: at least 1, unless there are no answers or the
    teacher set 0 %."""
    return -(-answers * percent // 100)


def _sample(answers: Sequence[AnswerToReview], size: int, seed: int) -> set[int]:
    by_exercise: dict[int, list[int]] = {}
    for answer in answers:
        by_exercise.setdefault(answer.exercise_id, []).append(answer.sheet_id)
    turns: list[tuple[int, str, int]] = [
        (turn, _draw(seed, "exercise", exercise_id), sheet_id)
        for exercise_id, sheet_ids in by_exercise.items()
        for turn, sheet_id in enumerate(sorted(sheet_ids, key=lambda s: _draw(seed, "answer", s)))
    ]
    return {sheet_id for _turn, _exercise, sheet_id in sorted(turns)[:size]}


def _draw(seed: int, kind: str, id: int) -> str:
    """The lot of an exercise or an answer: random, but always the same for the same seed (the
    random module's order may change with the Python version, and with the other answers)."""
    return hashlib.sha256(f"{seed}/{kind}/{id}".encode()).hexdigest()
