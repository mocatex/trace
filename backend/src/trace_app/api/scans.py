"""Scans of an exam: uploads, copies, pages and their images (M3)."""

import os
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, computed_field

from trace_app.api.common import IdsIn
from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.db.models.scan import Page, Submission
from trace_app.domain.scans import MAX_PAGES_PER_COPY, UploadStatus, WarningCode
from trace_app.domain.strip import Strip, StripPage
from trace_app.services import scans
from trace_app.services.scans import ScanFile, Scans

router = APIRouter(tags=["scans"], responses=ERROR_RESPONSES)


class UploadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    form_id: int | None
    """None: a mixed stack (variant chosen per copy)."""
    kind: Literal["stack", "per_student"]
    original_name: str
    page_count: int
    status: UploadStatus
    job_id: int | None
    """The job rendering it: its progress, pause and cancel."""
    split_method: Literal["first_pages", "page_count", "file"] | None
    arranged_by_hand: bool
    """Its copies were changed in the page strip: a new number of pages per copy doesn't
    split it again."""
    created_at: datetime


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    upload_id: int
    copy_id: int | None = Field(validation_alias="submission_id")
    """None: set aside, or not split into copies yet."""
    source_index: int
    """Its page in the uploaded PDF, from 0."""
    rotation: Literal[0, 90, 180, 270]
    """Degrees clockwise, applied when shown."""
    rendered: bool
    width: int | None
    height: int | None
    empty: bool
    set_aside: bool
    auto_rotated: bool
    """TRACE turned it: for the teacher to check."""

    @computed_field
    @property
    def image_url(self) -> str:
        return f"/api/pages/{self.id}/image"

    @computed_field
    @property
    def thumbnail_url(self) -> str:
        return f"/api/pages/{self.id}/thumbnail"


class CopyOut(BaseModel):
    id: int
    form_id: int | None
    """None: undecided (from a mixed stack)."""
    page_ids: list[int]
    """In order; pages set aside belong to no copy."""
    graded: bool
    """It has AI grades: a change to its pages deletes them, so the app asks first."""
    released: bool
    """The student has their report: nothing of the copy changes any more."""


class ScanWarningOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: WarningCode
    ids: list[int]
    """The copies it's about."""
    count: int
    """How many copies are missing or extra."""


class ScansOut(BaseModel):
    pages_per_copy: int | None
    students: int
    """Active students of the class."""
    uploads: list[UploadOut]
    copies: list[CopyOut]
    pages: list[PageOut]
    """In the order of the page strip."""
    warnings: list[ScanWarningOut]


class PagesPerCopyIn(BaseModel):
    pages_per_copy: int = Field(ge=1, le=MAX_PAGES_PER_COPY)
    drop_regions: bool = False
    """Delete the template regions on the pages after the new count (the teacher confirmed);
    without it, 409 `pages_per_copy_regions` names them."""
    delete_grades: bool = False
    """Delete the AI grades of graded copies this changes (the teacher confirmed); without
    it, 409 `copies_graded` names those copies."""


class StripCopyIn(BaseModel):
    id: int | None
    """An existing copy, or None for a new one."""


class StripPageIn(BaseModel):
    id: int
    rotation: Literal[0, 90, 180, 270]
    """Degrees clockwise."""
    copy_index: int | None = Field(ge=0)
    """Its copy: an index into `copies`; None: set aside."""


class StripIn(BaseModel):
    """The whole page strip: the copies in order, and every page of a prepared upload in order
    (set-aside pages at their place). A copy is one piece: only set-aside pages may lie
    between its pages."""

    copies: list[StripCopyIn]
    pages: list[StripPageIn]
    delete_grades: bool = False
    """Delete the AI grades of graded copies this changes (the teacher confirmed); without
    it, 409 `copies_graded` names those copies."""


@router.get(path="/exams/{exam_id}/scans")
def get_scans(exam_id: int, session: SessionDep) -> ScansOut:
    return _out(scans.get_scans(session, exam_id))


@router.post(path="/exams/{exam_id}/uploads", status_code=status.HTTP_201_CREATED)
def upload_scans(
    exam_id: int,
    files: Annotated[list[UploadFile], File(description="PDFs")],
    kind: Annotated[Literal["stack", "per_student"], Form()],
    session: SessionDep,
    data_dir: DataDirDep,
    form_id: Annotated[int | None, Form(description="Empty: a mixed stack")] = None,
    pages_per_copy: Annotated[
        int | None, Form(ge=1, le=MAX_PAGES_PER_COPY, description="Required at the first upload")
    ] = None,
    drop_regions: Annotated[
        bool, Form(description="With fewer pages: delete the regions on the pages after them")
    ] = False,
) -> ScansOut:
    """Each file becomes an upload; one job renders them all and splits them into copies."""
    scans.upload_scans(
        session,
        data_dir,
        exam_id,
        files=[ScanFile(name=file.filename or "", content=file.file) for file in files],
        kind=kind,
        form_id=form_id,
        pages_per_copy=pages_per_copy,
        drop_regions=drop_regions,
    )
    return _out(scans.get_scans(session, exam_id))


@router.put(path="/exams/{exam_id}/pages-per-copy")
def set_pages_per_copy(exam_id: int, body: PagesPerCopyIn, session: SessionDep) -> ScansOut:
    """Stacks that were split by the page count are split again. 409
    `pages_per_copy_regions` (the regions' ids) when template regions lie after the new count,
    unless `drop_regions`."""
    scans.set_pages_per_copy(
        session,
        exam_id,
        pages_per_copy=body.pages_per_copy,
        drop_regions=body.drop_regions,
        delete_grades=body.delete_grades,
    )
    return _out(scans.get_scans(session, exam_id))


@router.put(path="/exams/{exam_id}/strip")
def arrange_strip(exam_id: int, body: StripIn, session: SessionDep) -> ScansOut:
    """The strip after a change by hand (turn, cut, join, move, set aside, bring back); Undo
    sends the strip from before. 409 `strip_changed` when an upload was added or deleted
    meanwhile (reload), `strip_invalid` for a strip that breaks the rules."""
    scans.arrange_strip(
        session,
        exam_id,
        strip=Strip(
            copies=tuple(copy.id for copy in body.copies),
            pages=tuple(
                StripPage(id=page.id, rotation=page.rotation, copy=page.copy_index)
                for page in body.pages
            ),
        ),
        delete_grades=body.delete_grades,
    )
    return _out(scans.get_scans(session, exam_id))


@router.post(path="/exams/{exam_id}/turned-pages-checked")
def check_turned_pages(exam_id: int, session: SessionDep) -> ScansOut:
    """The teacher looked at the pages TRACE turned: they aren't pointed out any more."""
    scans.check_turned_pages(session, exam_id)
    return _out(scans.get_scans(session, exam_id))


class UploadsDeleteIn(IdsIn):
    delete_grades: bool = False
    """Delete the AI grades of graded copies this changes (the teacher confirmed); without
    it, 409 `copies_graded` names those copies."""


@router.post(path="/uploads/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_uploads(body: UploadsDeleteIn, session: SessionDep, data_dir: DataDirDep) -> Response:
    """With their pages and files; copies left without pages go too."""
    scans.delete_uploads(session, data_dir, upload_ids=body.ids, delete_grades=body.delete_grades)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(path="/pages/{page_id}/image", response_class=FileResponse)
def page_image(
    page_id: int, request: Request, session: SessionDep, data_dir: DataDirDep
) -> Response:
    """The page as scanned (WebP); `rotation` is applied when it's shown."""
    return _image(request, scans.page_file(session, data_dir, page_id, thumbnail=False))


@router.get(path="/pages/{page_id}/thumbnail", response_class=FileResponse)
def page_thumbnail(
    page_id: int, request: Request, session: SessionDep, data_dir: DataDirDep
) -> Response:
    return _image(request, scans.page_file(session, data_dir, page_id, thumbnail=True))


def _image(request: Request, path: Path) -> Response:
    """The picture, or "304 Not Modified" if the browser has it already. It asks every time
    (`no-cache`): the same address can show another picture, e.g. after the dev data was
    rebuilt (a fresh database counts its ids from 1 again). The ETag changes with the file."""
    stat: os.stat_result = path.stat()
    etag: str = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
    headers: dict[str, str] = {"ETag": etag, "Cache-Control": "no-cache"}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    return FileResponse(path=path, media_type="image/webp", stat_result=stat, headers=headers)


def _out(found: Scans) -> ScansOut:
    return ScansOut(
        pages_per_copy=found.exam.pages_per_copy,
        students=found.students,
        uploads=[UploadOut.model_validate(upload) for upload in found.uploads],
        copies=[_copy(copy, graded=copy.id in found.graded) for copy in found.copies],
        pages=[PageOut.model_validate(page) for page in found.pages],
        warnings=[ScanWarningOut.model_validate(warning) for warning in found.warnings],
    )


def _copy(copy: Submission, graded: bool) -> CopyOut:
    pages: list[Page] = copy.pages
    return CopyOut(
        id=copy.id,
        form_id=copy.form_id,
        page_ids=[page.id for page in pages],
        graded=graded,
        released=copy.released,
    )
