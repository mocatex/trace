from decimal import Decimal

import pytest

from trace_app.domain.marks import HALF_MARKS, SwissScale, points_needed


@pytest.mark.parametrize(
    argnames=("points", "mark"),
    argvalues=[
        ("48", "6.00"),  # points_for_top_mark reached
        ("50", "6.00"),  # above it: still 6
        ("24", "3.50"),
        ("0", "1.00"),
        ("37.5", "4.91"),  # 1 + 5 * 37.5 / 48 = 4.90625
    ],
)
def test_swiss_scale(points: str, mark: str) -> None:
    scale = SwissScale(points_for_top_mark=Decimal(48))
    assert scale.mark(points=Decimal(points)) == Decimal(mark)


def test_marks_are_rounded_half_up() -> None:
    # 1 + 5 * 29.48 / 40 = 4.685 exactly: half up gives 4.69 (Python's round() would give 4.68)
    assert SwissScale(points_for_top_mark=Decimal(40)).mark(points=Decimal("29.48")) == Decimal(
        "4.69"
    )


def test_invalid_input_is_refused() -> None:
    with pytest.raises(expected_exception=ValueError, match="more than 0"):
        SwissScale(points_for_top_mark=Decimal(0))
    with pytest.raises(expected_exception=ValueError, match="negative"):
        SwissScale(points_for_top_mark=Decimal(10)).mark(points=Decimal(-1))


def test_points_needed_per_half_mark() -> None:
    needed = dict(
        points_needed(
            scale=SwissScale(points_for_top_mark=Decimal(48)),
            marks=HALF_MARKS,
            point_step=Decimal("0.5"),
        )
    )
    assert len(needed) == 11
    assert needed[Decimal(1)] == 0
    assert needed[Decimal(4)] == Decimal(29)  # 28.5 points give 3.97
    assert needed[Decimal("5.5")] == Decimal("43.5")  # 43 points give 5.48
    assert needed[Decimal(6)] == Decimal(48)


def test_points_needed_count_the_rounded_mark() -> None:
    # 29.48 points give 4.685, rounded 4.69; 29.47 give 4.68
    assert points_needed(
        scale=SwissScale(points_for_top_mark=Decimal(40)),
        marks=[Decimal("4.69")],
        point_step=Decimal("0.01"),
    ) == [(Decimal("4.69"), Decimal("29.48"))]


def test_the_top_mark_may_need_the_next_step() -> None:
    # 47.75 points give a 6, but with steps of 0.5 only 48 can be reached
    assert points_needed(
        scale=SwissScale(points_for_top_mark=Decimal("47.75")),
        marks=[Decimal(6)],
        point_step=Decimal("0.5"),
    ) == [(Decimal(6), Decimal(48))]


def test_points_needed_need_a_step() -> None:
    with pytest.raises(expected_exception=ValueError, match="point_step"):
        points_needed(
            scale=SwissScale(points_for_top_mark=Decimal(10)),
            marks=HALF_MARKS,
            point_step=Decimal(0),
        )
