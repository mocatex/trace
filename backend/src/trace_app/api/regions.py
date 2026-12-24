"""Regions of an exam: where the answers are on a copy's pages, and what is hidden from the AI
(M5)."""

from typing import Literal, Self

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.domain.regions import Rect, RegionOutsideError
from trace_app.domain.scans import MAX_PAGES_PER_COPY
from trace_app.ingestion.crops import MARGIN
from trace_app.services import regions
from trace_app.services.regions import TemplateRegion

router = APIRouter(tags=["regions"], responses=ERROR_RESPONSES)


class RegionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    form_id: int
    kind: Literal["answer", "mask"]
    exercise_id: int | None
    """The answer's exercise; None for a mask."""
    page: int
    """The page's place in a copy: 1, 2, …"""
    x: float
    """Fractions of the page as shown (after its rotation), from the top left."""
    y: float
    width: float
    height: float


class RegionsOut(BaseModel):
    regions: list[RegionOut]
    """The template regions of every form, by form, page and id."""
    margin_pixels: int = MARGIN
    """Added on every side when a region is cut, in pixels of a rendered page (5 mm)."""


class RegionIn(BaseModel):
    id: int | None = None
    """None for a new region; an existing one keeps its id."""
    kind: Literal["answer", "mask"]
    exercise_id: int | None = None
    """Required for an answer; none for a mask."""
    page: int = Field(ge=1, le=MAX_PAGES_PER_COPY)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.kind == "answer") != (self.exercise_id is not None):
            raise ValueError("An answer region names its exercise; a mask names none")
        try:
            self.rect()
        except RegionOutsideError as error:
            raise ValueError(str(error)) from error
        return self

    def rect(self) -> Rect:
        return Rect(x=self.x, y=self.y, width=self.width, height=self.height)


class TemplateIn(BaseModel):
    regions: list[RegionIn] = Field(max_length=500)
    """All template regions of the form, as the editor has them now."""


@router.get(path="/exams/{exam_id}/regions")
def get_regions(exam_id: int, session: SessionDep) -> RegionsOut:
    return _out(session, exam_id)


@router.put(path="/forms/{form_id}/regions")
def save_template(form_id: int, body: TemplateIn, session: SessionDep) -> RegionsOut:
    """The form's template after a change in the editor (draw, move, resize, assign, delete,
    "one page per exercise"); Undo sends the regions from before. Regions with an id keep
    it. 409 `regions_changed` when a region was deleted meanwhile (reload)."""
    exam_id: int = regions.save_template(
        session,
        form_id=form_id,
        regions=[
            TemplateRegion(
                id=region.id,
                kind=region.kind,
                exercise_id=region.exercise_id,
                page=region.page,
                rect=region.rect(),
            )
            for region in body.regions
        ],
    )
    return _out(session, exam_id)


def _out(session: SessionDep, exam_id: int) -> RegionsOut:
    return RegionsOut(
        regions=[RegionOut.model_validate(r) for r in regions.get_regions(session, exam_id)]
    )
