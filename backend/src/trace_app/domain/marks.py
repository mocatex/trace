"""Marks: total points → mark on the grade scale (spec §4.10)."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

TWO_PLACES: Decimal = Decimal("0.01")


class GradeScale(Protocol):
    """Turns total points into a mark. Only the Swiss scale exists; others can be added."""

    def mark(self, points: Decimal) -> Decimal: ...


@dataclass(frozen=True)
class SwissScale:
    """Swiss scale 1 to 6, 6 is best, linear: `1 + 5 * min(points, top) / top`.

    Rounded to two places, half up (4.685 → 4.69). `points_for_top_mark` is the exam
    total, or lower: with 48 of 50, 48 points and more give a 6.
    """

    points_for_top_mark: Decimal

    def __post_init__(self) -> None:
        if self.points_for_top_mark <= 0:
            raise ValueError("points_for_top_mark must be more than 0")

    def mark(self, points: Decimal) -> Decimal:
        if points < 0:
            raise ValueError("points can't be negative")
        share: Decimal = min(points, self.points_for_top_mark) / self.points_for_top_mark
        return (1 + 5 * share).quantize(exp=TWO_PLACES, rounding=ROUND_HALF_UP)
