"""Regions of an exam: where the answers are on a copy's pages, and what is hidden from the AI
(M5)."""

from typing import Literal, Self

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator

from trace_app.api.deps import SessionDep, SettingsDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.domain.regions import Rect, RegionOutsideError
from trace_app.domain.scans import MAX_PAGES_PER_COPY
from trace_app.ingestion.crops import MARGIN
from trace_app.services import name_reading, regions
from trace_app.services.regions import CopyRegion, TemplateRegion

router = APIRouter(tags=["regions"], responses=ERROR_RESPONSES)


class RegionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    form_id: int
    submission_id: int | None
    """None: the form's template, for every copy. Else the copy whose own region it is."""
    replaces_id: int | None
    """A copy's region that replaces this template region for the copy; None for the
    template's and a copy's extra regions."""
    kind: Literal["answer", "mask", "name"]
    """`mask` and `name` (the name box, at most one per form) are never seen by the AI."""
    exercise_id: int | None
    """The answer's exercise; None for a mask or the name box."""
    page: int
    """The page's place in a copy: 1, 2, …"""
    x: float
    """Fractions of the page as shown (after its rotation), from the top left."""
    y: float
    width: float
    height: float


class RegionsOut(BaseModel):
    regions: list[RegionOut]
    """The regions of every form: each form's template, then the copies' own; by form, copy,
    page and id."""
    margin_pixels: int = MARGIN
    """Added on every side when a region is cut, in pixels of a rendered page (5 mm)."""


class RegionIn(BaseModel):
    id: int | None = None
    """None for a new region; an existing one keeps its id."""
    kind: Literal["answer", "mask", "name"]
    exercise_id: int | None = None
    """Required for an answer; none for a mask or the name box."""
    page: int = Field(ge=1, le=MAX_PAGES_PER_COPY)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.kind == "answer") != (self.exercise_id is not None):
            raise ValueError("An answer region names its exercise; a mask or name box none")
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


class CopyRegionIn(RegionIn):
    replaces_id: int | None = None
    """The template region it replaces for this copy (same exercise, or a mask for a mask);
    None for an extra region."""


class CopyRegionsIn(BaseModel):
    regions: list[CopyRegionIn] = Field(max_length=500)
    """All of the copy's own regions, as the editor has them now."""


@router.get(path="/exams/{exam_id}/regions")
def get_regions(exam_id: int, session: SessionDep) -> RegionsOut:
    return _out(session, exam_id)


@router.put(path="/forms/{form_id}/regions")
def save_template(
    form_id: int, body: TemplateIn, session: SessionDep, settings: SettingsDep
) -> RegionsOut:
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
    if settings.name_reader:
        name_reading.start(session, exam_id)  # a moved name box is read again
    return _out(session, exam_id)


@router.put(path="/copies/{copy_id}/regions")
def save_copy_regions(
    copy_id: int, body: CopyRegionsIn, session: SessionDep, settings: SettingsDep
) -> RegionsOut:
    """A copy's own regions after a change in the editor ("only this copy"): a template
    region moved for this copy, or an extra region (an answer on an extra sheet, a name in
    the margin). 409 `copy_variant_unknown`, `region_page_outside`,
    `region_replacement_differs`, `regions_changed`."""
    exam_id: int = regions.save_copy_regions(
        session,
        copy_id=copy_id,
        regions=[
            CopyRegion(
                id=region.id,
                kind=region.kind,
                exercise_id=region.exercise_id,
                page=region.page,
                rect=region.rect(),
                replaces_id=region.replaces_id,
            )
            for region in body.regions
        ],
    )
    if settings.name_reader:
        name_reading.start(session, exam_id)  # a moved name box is read again
    return _out(session, exam_id)


def _out(session: SessionDep, exam_id: int) -> RegionsOut:
    return RegionsOut(
        regions=[RegionOut.model_validate(r) for r in regions.get_regions(session, exam_id)]
    )
