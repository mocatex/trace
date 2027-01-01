"""Answer sheets: a copy's answers, and each answer's pictures exactly as the AI gets them."""

import io
from typing import Literal

from fastapi import APIRouter, Response
from PIL import Image
from pydantic import BaseModel

from trace_app.api.deps import DataDirDep, SessionDep, WritingSessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.services import answer_sheets, blanks
from trace_app.services.answer_sheets import Answer, ExerciseCheck, Part, Picture

router = APIRouter(tags=["answer sheets"], responses=ERROR_RESPONSES)


class FrameOut(BaseModel):
    """Fractions of the picture, from its top left."""

    x: float
    y: float
    width: float
    height: float


class AnswerPartOut(BaseModel):
    page: int
    """The page of the copy it's cut from: 1, 2, …"""
    on_copy: bool
    """False if the copy has fewer pages (an extra sheet missing, a copy cut short): this
    part can't be cut."""
    picture_url: str | None
    """The part as the AI gets it (PNG); None if it can't be cut. Its `v` changes whenever the
    picture does, so a browser never reuses an outdated one."""
    grid_url: str | None
    """The same picture, small (WebP), for the outlier check's grid."""
    frame: FrameOut | None
    """Where the region lies inside the picture; the rest is the margin TRACE adds."""


class BlankOut(BaseModel):
    is_blank: bool
    """Not sent to the AI; 0 points and a `blank` flag."""
    blank_by_teacher: bool
    """`is_blank` is the teacher's choice, not what TRACE measured."""
    ink: float | None
    """mm² written inside the answer's regions (printed straight lines left out); below 1 it's
    blank. None while it can't be measured: no region yet, a page the copy lacks."""


class AnswerSheetOut(BlankOut):
    id: int
    exercise_id: int
    pseudonym: str
    """The answer's only name in an AI request, e.g. "K7M2-Q9XD"."""
    content_type: Literal["image", "text"]
    parts: list[AnswerPartOut]
    """The pictures the answer is cut into, one per region, in reading order; none while its
    exercise has no region."""


@router.get(path="/copies/{copy_id}/answer-sheets")
def answer_sheets_of_copy(
    copy_id: int, session: WritingSessionDep, data_dir: DataDirDep
) -> list[AnswerSheetOut]:
    """In the order of the form's exercises; none while the copy's variant isn't known.
    Answers not measured since their pictures changed are measured first (about 65 ms each)."""
    answers: list[Answer] = answer_sheets.answers_of_copy(session, copy_id)
    blanks.measure(session, data_dir, answers)
    return [sheet_out(answer) for answer in answers]


class BlankIn(BaseModel):
    blank: bool


@router.put(path="/answer-sheets/{sheet_id}/blank")
def set_blank(
    sheet_id: int, body: BlankIn, session: SessionDep, data_dir: DataDirDep
) -> AnswerSheetOut:
    """The teacher's choice, kept whatever TRACE measures later; choosing what TRACE measured
    lets TRACE decide again. Only while the scans are open: 409 scans_not_started,
    exam_locked, class_archived, module_archived."""
    return sheet_out(blanks.set_blank(session, data_dir, sheet_id, body.blank))


class CopyAnswerOut(BlankOut):
    copy_id: int
    sheet_id: int
    parts: list[AnswerPartOut]
    own_regions: bool
    """The copy has its own regions for this answer (or masks on its pages)."""
    page_missing: bool
    """A part is on a page the copy doesn't have."""


class ExtraPagesOut(BaseModel):
    copy_id: int
    pages: list[int]
    """Pages after the printed ones (an extra sheet) that no answer region covers."""


class ExerciseCheckOut(BaseModel):
    answers: list[CopyAnswerOut]
    """Every copy of the exercise's form whose variant is known, by copy id."""
    extra_pages: list[ExtraPagesOut]


@router.get(path="/exercises/{exercise_id}/check")
def check_exercise(
    exercise_id: int, session: WritingSessionDep, data_dir: DataDirDep
) -> ExerciseCheckOut:
    """The outlier check: every copy's answer to the exercise, with what is sure to be wrong
    (a page the copy lacks, an extra page no answer covers) and which are blank. Answers not
    measured since their pictures changed are measured first (about 65 ms each)."""
    check: ExerciseCheck = answer_sheets.check_exercise(session, data_dir, exercise_id)
    blanks.measure(session, data_dir, [copy.answer for copy in check.copies])
    return ExerciseCheckOut(
        answers=[
            CopyAnswerOut(
                copy_id=copy.copy_id,
                sheet_id=copy.answer.sheet.id,
                parts=parts_out(copy.answer),
                own_regions=copy.own_regions,
                page_missing=copy.page_missing,
                is_blank=copy.answer.sheet.is_blank,
                blank_by_teacher=copy.answer.sheet.blank_choice is not None,
                ink=copy.answer.sheet.ink,
            )
            for copy in check.copies
        ],
        extra_pages=[
            ExtraPagesOut(copy_id=copy_id, pages=pages)
            for copy_id, pages in check.extra_pages.items()
        ],
    )


GRID_SIZE: tuple[int, int] = (800, 1600)
"""At most, in pixels: sharp in the grid's largest size on a high-resolution screen."""


@router.get(
    path="/answer-sheets/{sheet_id}/parts/{part}",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
def answer_part(
    sheet_id: int,
    part: int,
    session: SessionDep,
    data_dir: DataDirDep,
    size: Literal["full", "grid"] = "full",
    v: str | None = None,
) -> Response:
    """Part `part` (from 1), exactly what the AI gets: cut afresh from the page. `full` is the
    PNG the AI gets; `grid` a small WebP for the outlier check. With the current `v` (from
    `picture_url`) the browser may keep it: the address changes whenever the picture does."""
    picture: Picture = answer_sheets.answer_picture(session, data_dir, sheet_id, part)
    image: Image.Image = picture.image
    out = io.BytesIO()
    if size == "grid":
        image = image.copy()
        image.thumbnail(size=GRID_SIZE)
        image.save(fp=out, format="WEBP", quality=80)
    else:
        image.save(fp=out, format="PNG")
    cache: str = "private, max-age=31536000, immutable" if v == picture.version else "no-store"
    return Response(
        content=out.getvalue(),
        media_type="image/webp" if size == "grid" else "image/png",
        headers={"Cache-Control": cache},
    )


def sheet_out(answer: Answer) -> AnswerSheetOut:
    sheet: AnswerSheet = answer.sheet
    return AnswerSheetOut(
        id=sheet.id,
        exercise_id=sheet.exercise_id,
        pseudonym=sheet.pseudonym,
        content_type="text" if sheet.content_type == "text" else "image",
        parts=parts_out(answer),
        is_blank=sheet.is_blank,
        blank_by_teacher=sheet.blank_choice is not None,
        ink=sheet.ink,
    )


def parts_out(answer: Answer) -> list[AnswerPartOut]:
    """The answer's pictures as the AI gets them, with their links."""
    out: list[AnswerPartOut] = []
    for number, part in enumerate(answer.parts, start=1):
        url: str | None = _url(answer, number, part)
        out.append(
            AnswerPartOut(
                page=part.area.page,
                on_copy=url is not None,
                picture_url=url,
                grid_url=None if url is None else f"{url}&size=grid",
                frame=None if part.frame is None or url is None else FrameOut(**vars(part.frame)),
            )
        )
    return out


def _url(answer: Answer, number: int, part: Part) -> str | None:
    if part.version is None:
        return None
    return f"/api/answer-sheets/{answer.sheet.id}/parts/{number}?v={part.version}"
