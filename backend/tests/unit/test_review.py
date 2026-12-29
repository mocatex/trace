"""The review set (spec §4.6): every flagged answer, every answer a consistency warning names,
and a random sample of the rest, spread over the exercises and always the same for a seed."""

from collections import Counter
from collections.abc import Collection

import pytest

from trace_app.domain.review import AnswerToReview, ReviewReason, review_set, sample_size

EXERCISES: int = 6
STUDENTS: int = 20


def answers(
    flagged: Collection[int] = (),
    warned: Collection[int] = (),
    exercises: int = EXERCISES,
    students: int = STUDENTS,
) -> list[AnswerToReview]:
    """Sheets 1, 2, … by student and exercise (sheet 1 is exercise 1, sheet 2 exercise 2, …)."""
    return [
        AnswerToReview(
            sheet_id=sheet,
            exercise_id=(sheet - 1) % exercises + 1,
            flagged=sheet in flagged,
            warned=sheet in warned,
        )
        for sheet in range(1, exercises * students + 1)
    ]


def sampled(found: dict[int, ReviewReason]) -> set[int]:
    return {sheet for sheet, reason in found.items() if reason == "sample"}


@pytest.mark.parametrize(
    argnames=("count", "percent", "expected"),
    argvalues=[
        (120, 5, 6),  # the spec's example: 20 students, 6 exercises
        (121, 5, 7),  # rounded up
        (3, 5, 1),  # at least 1
        (0, 5, 0),
        (120, 0, 0),  # switched off
        (120, 100, 120),
    ],
)
def test_the_sample_is_a_share_of_the_rest_rounded_up(
    count: int, percent: int, expected: int
) -> None:
    assert sample_size(count, percent) == expected


def test_flagged_and_warned_answers_are_all_in_it_and_the_sample_comes_from_the_rest() -> None:
    found = review_set(answers(flagged={3, 50}, warned={50, 7}), sample_percent=5, seed=1)
    assert {s: r for s, r in found.items() if r != "sample"} == {
        3: "flag",
        7: "consistency",
        50: "flag",  # both: counts as flagged
    }
    assert len(sampled(found)) == 6  # 5 % of the other 117, rounded up
    assert list(found) == sorted(found)  # in the answers' order


def test_a_late_exam_is_checked_as_a_whole_and_leaves_the_sample_as_it_was() -> None:
    before = review_set(answers(), sample_percent=5, seed=1)
    late = [
        AnswerToReview(sheet_id=200 + n, exercise_id=20 + n, flagged=n == 0, warned=False, few=True)
        for n in range(3)
    ]
    after = review_set([*answers(), *late], sample_percent=5, seed=1)
    assert after == before | {200: "flag", 201: "few_answers", 202: "few_answers"}


@pytest.mark.parametrize(argnames="seed", argvalues=range(20))
def test_the_sample_is_spread_over_the_exercises(seed: int) -> None:
    exercise_of: dict[int, int] = {a.sheet_id: a.exercise_id for a in answers()}
    for percent, each in ((5, 1), (10, 2)):
        found = sampled(review_set(answers(), percent, seed))
        assert Counter(exercise_of[s] for s in found) == dict.fromkeys(
            range(1, EXERCISES + 1), each
        )


def test_an_exercise_without_answers_left_passes_its_turn_on() -> None:
    first: set[int] = {a.sheet_id for a in answers() if a.exercise_id == 1}
    found = sampled(review_set(answers(flagged=first), sample_percent=10, seed=4))
    assert len(found) == 10  # of the 100 others, 2 per exercise
    assert not found & first


def test_the_same_seed_gives_the_same_sample_and_another_one_another() -> None:
    once = review_set(answers(), sample_percent=5, seed=7)
    again = review_set(list(reversed(answers())), sample_percent=5, seed=7)
    assert once == again  # whatever order the answers come in
    others = {frozenset(sampled(review_set(answers(), 5, seed))) for seed in range(20)}
    assert len(others) == 20


def test_every_answer_can_be_drawn() -> None:
    """No answer or exercise is left out, also when there are fewer checks than exercises."""
    few = answers(exercises=5, students=4)  # 20 answers: 1 check
    drawn: Counter[int] = Counter()
    for seed in range(1000):
        [sheet] = sampled(review_set(few, sample_percent=5, seed=seed))
        drawn[sheet] += 1
    assert set(drawn) == {a.sheet_id for a in few}
    assert max(drawn.values()) < 100  # about 50 each


def test_a_new_flag_only_moves_that_exercise_s_part_of_the_sample() -> None:
    """An answer graded again may get a flag; the answers checked already stay in the sample."""
    before = sampled(review_set(answers(), sample_percent=5, seed=3))
    for sheet in before:
        after = sampled(review_set(answers(flagged={sheet}), sample_percent=5, seed=3))
        assert before - after == {sheet}
    for sheet in {a.sheet_id for a in answers()} - before:
        assert sampled(review_set(answers(flagged={sheet}), 5, seed=3)) == before
