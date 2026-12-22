"""Marks: total points → mark on the grade scale (spec §4.10)."""

from collections.abc import Sequence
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


HALF_MARKS: tuple[Decimal, ...] = tuple(Decimal(n) / 2 for n in range(2, 13))
"""1.0, 1.5, … 6.0: the rows of a mark table."""


def points_needed(
    scale: GradeScale, marks: Sequence[Decimal], point_step: Decimal
) -> list[tuple[Decimal, Decimal]]:
    """For each mark, the fewest points (a multiple of `point_step`) that reach it, as
    (mark, points), lowest mark first. The mark is rounded first, as on a report: with 48
    points for a 6 and steps of 0.5, a 4.0 needs 29 points (28.5 points give 3.97).

    Every mark must be reachable: the top mark is, at `points_for_top_mark` or the next
    step above it.
    """
    if point_step <= 0:
        raise ValueError("point_step must be more than 0")
    needed: list[tuple[Decimal, Decimal]] = []
    points: Decimal = Decimal(0)
    for mark in sorted(marks):
        while scale.mark(points) < mark:
            points += point_step
        needed.append((mark, points))
    return needed
