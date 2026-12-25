"""Answer sheets: a copy's answers, and each answer's pictures exactly as the AI gets them."""

import io
from typing import Literal

from fastapi import APIRouter, Response
from PIL import Image
from pydantic import BaseModel

from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.services import answer_sheets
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


class AnswerSheetOut(BaseModel):
    id: int
    exercise_id: int
    pseudonym: str
    """The answer's only name in an AI request, e.g. "K7M2-Q9XD"."""
    content_type: Literal["image", "text"]
    is_blank: bool
    parts: list[AnswerPartOut]
    """The pictures the answer is cut into, one per region, in reading order; none while its
    exercise has no region."""


@router.get(path="/copies/{copy_id}/answer-sheets")
def answer_sheets_of_copy(copy_id: int, session: SessionDep) -> list[AnswerSheetOut]:
    """In the order of the form's exercises; none while the copy's variant isn't known."""
    answers: list[Answer] = answer_sheets.answers_of_copy(session, copy_id)
    return [
        AnswerSheetOut(
            id=answer.sheet.id,
            exercise_id=answer.sheet.exercise_id,
            pseudonym=answer.sheet.pseudonym,
            content_type="text" if answer.sheet.content_type == "text" else "image",
            is_blank=answer.sheet.is_blank,
            parts=_parts(answer),
        )
        for answer in answers
    ]


class CopyAnswerOut(BaseModel):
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
def check_exercise(exercise_id: int, session: SessionDep, data_dir: DataDirDep) -> ExerciseCheckOut:
    """The outlier check: every copy's answer to the exercise, with what is sure to be wrong
    (a page the copy lacks, an extra page no answer covers)."""
    check: ExerciseCheck = answer_sheets.check_exercise(session, data_dir, exercise_id)
    return ExerciseCheckOut(
        answers=[
            CopyAnswerOut(
                copy_id=copy.copy_id,
                sheet_id=copy.answer.sheet.id,
                parts=_parts(copy.answer),
                own_regions=copy.own_regions,
                page_missing=copy.page_missing,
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


def _parts(answer: Answer) -> list[AnswerPartOut]:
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
