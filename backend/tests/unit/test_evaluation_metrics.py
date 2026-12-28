"""The evaluation metrics against a hand calculation (M9 step 2)."""

from decimal import Decimal

from trace_app.domain.evaluation import (
    Metrics,
    Pair,
    mark_metrics,
    metrics,
    student_marks,
)
from trace_app.domain.marks import SwissScale

D = Decimal
HALF, ONE = D("0.5"), D(1)

# Exercise 1 (4 points, steps of 0.5) and exercise 2 (6 points, steps of 1).
PAIRS: list[Pair] = [
    Pair(student_id=1, exercise_id=1, teacher=D(3), ai=D("3.5"), point_step=HALF),  # +0.5
    Pair(student_id=1, exercise_id=2, teacher=D(2), ai=D(2), point_step=ONE),  # 0
    Pair(student_id=2, exercise_id=1, teacher=D(4), ai=D("2.5"), point_step=HALF),  # -1.5
    Pair(student_id=2, exercise_id=2, teacher=D(1), ai=D(2), point_step=ONE),  # +1
    Pair(student_id=3, exercise_id=1, teacher=D(2), ai=D(2), point_step=HALF),  # 0
]


def test_mean_difference_share_within_a_step_and_bias() -> None:
    # |diffs| 0.5, 0, 1.5, 1: mean 3 / 4 = 0.75. Within a step: 0.5 ≤ 0.5, 0, 1 ≤ 1 → 3 of 4.
    # Signed: 0.5 + 0 - 1.5 + 1 = 0.
    assert metrics(PAIRS[:4]) == Metrics(
        pairs=4,
        mean_absolute_difference=D("0.75"),
        within_one_step=D("0.75"),
        bias=D("0.00"),
    )


def test_rounding_and_a_biased_ai() -> None:
    pairs: list[Pair] = [
        Pair(student_id=1, exercise_id=1, teacher=D(2), ai=D(3), point_step=HALF),
        Pair(student_id=2, exercise_id=1, teacher=D(2), ai=D(2), point_step=HALF),
        Pair(student_id=3, exercise_id=1, teacher=D(2), ai=D(2), point_step=HALF),
    ]
    # 1 / 3 = 0.333… → 0.33; 2 of 3 within a step → 0.6667; AI higher on average.
    assert metrics(pairs) == Metrics(
        pairs=3,
        mean_absolute_difference=D("0.33"),
        within_one_step=D("0.6667"),
        bias=D("0.33"),
    )


def test_no_pairs_no_numbers() -> None:
    assert metrics([]) == Metrics(
        pairs=0, mean_absolute_difference=None, within_one_step=None, bias=None
    )


def test_marks_only_for_students_with_every_exercise() -> None:
    scale = SwissScale(points_for_top_mark=D(10))
    found = student_marks(
        PAIRS,
        exercises_of={1: frozenset({1, 2}), 2: frozenset({1, 2}), 3: frozenset({1, 2})},
        scales={1: scale, 2: scale, 3: scale},
    )
    # Student 1: 5 → 3.5 by the teacher, 5.5 → 3.75 by the AI. Student 2: 5 → 3.5, 4.5 → 3.25.
    # Student 3 has no pair for exercise 2: no marks.
    assert [
        (m.student_id, m.teacher_points, m.ai_points, m.teacher_mark, m.ai_mark) for m in found
    ] == [
        (1, D(5), D("5.5"), D("3.50"), D("3.75")),
        (2, D(5), D("4.5"), D("3.50"), D("3.25")),
    ]
    assert [m.mark_difference for m in found] == [D("0.25"), D("-0.25")]
    assert mark_metrics(found) == Metrics(
        pairs=2,
        mean_absolute_difference=D("0.25"),
        within_one_step=D("1.0000"),  # both within half a mark
        bias=D("0.00"),
    )


def test_a_mark_further_off_than_half_a_mark() -> None:
    scale = SwissScale(points_for_top_mark=D(4))
    pair = Pair(student_id=1, exercise_id=1, teacher=D(4), ai=D(2), point_step=HALF)
    [found] = student_marks([pair], exercises_of={1: frozenset({1})}, scales={1: scale})
    assert (found.teacher_mark, found.ai_mark) == (D("6.00"), D("3.50"))
    assert mark_metrics([found]) == Metrics(
        pairs=1,
        mean_absolute_difference=D("2.50"),
        within_one_step=D("0.0000"),
        bias=D("-2.50"),
    )
