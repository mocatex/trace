from decimal import Decimal

import pytest

from trace_app.domain.marks import SwissScale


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
