"""Points: exact decimals with at most two places (e.g. 4.5 or 0.25).

Floats can't hold 0.1 exactly, and marks are rounded to two places, so points are
`Decimal`s everywhere in TRACE. In JSON they are plain numbers (4.5, not "4.5").
"""

from decimal import Decimal
from typing import Annotated

from pydantic import Field, PlainSerializer

Points = Annotated[
    Decimal,
    Field(ge=0, max_digits=8, decimal_places=2),
    PlainSerializer(func=float, return_type=float, when_used="json"),
]
"""Zero or more points, at most two decimal places; a number in JSON."""

PositivePoints = Annotated[
    Decimal,
    Field(gt=0, max_digits=8, decimal_places=2),
    PlainSerializer(func=float, return_type=float, when_used="json"),
]
"""Like `Points`, but more than zero (maximum points, point steps)."""


def fits_step(points: Decimal, step: Decimal) -> bool:
    """Whether `points` is a whole multiple of `step` (4.5 fits 0.5; 4.25 doesn't)."""
    return points % step == 0


def points_text(points: Decimal) -> str:
    """Points as people write them: 4.50 → "4.5", 3.00 → "3"."""
    return format(points.normalize(), "f")
