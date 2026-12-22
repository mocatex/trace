"""/api/mark-scale: which points give which mark, for the preview while setting up an exam."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel

from trace_app.api.errors import ERROR_RESPONSES
from trace_app.domain.marks import HALF_MARKS, SwissScale, points_needed
from trace_app.domain.points import Points, PositivePoints

router = APIRouter(tags=["marks"], responses=ERROR_RESPONSES)


class PointsNeededOut(BaseModel):
    mark: Points
    """A half mark: 1.0, 1.5, … 6.0."""
    points: Points
    """The fewest points that give it."""


class MarkScaleOut(BaseModel):
    points_needed: list[PointsNeededOut]
    """Every half mark, lowest first."""
    mark: Points | None
    """The mark for `points`, if asked for."""


@router.get(path="/mark-scale")
def get_mark_scale(
    points_for_top_mark: Annotated[PositivePoints, Query(le=1000)],
    point_step: PositivePoints,
    points: Points | None = None,
) -> MarkScaleOut:
    """The Swiss scale for an exam's settings, before they are saved: the points needed for
    each half mark (in multiples of `point_step`), and the mark for `points`."""
    scale = SwissScale(points_for_top_mark=points_for_top_mark)
    needed: list[tuple[Decimal, Decimal]] = points_needed(
        scale=scale, marks=HALF_MARKS, point_step=point_step
    )
    return MarkScaleOut(
        points_needed=[PointsNeededOut(mark=mark, points=p) for mark, p in needed],
        mark=None if points is None else scale.mark(points=points),
    )
