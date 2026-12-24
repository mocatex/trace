"""Answer sheets: a copy's answers, and each answer's pictures exactly as the AI gets them."""

import io
from typing import Literal

from fastapi import APIRouter, Response
from PIL import Image
from pydantic import BaseModel

from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.services import answer_sheets
from trace_app.services.answer_sheets import Answer

router = APIRouter(tags=["answer sheets"], responses=ERROR_RESPONSES)


class AnswerPartOut(BaseModel):
    page: int
    """The page of the copy it's cut from: 1, 2, …"""
    on_copy: bool
    """False if the copy has fewer pages (an extra sheet missing, a copy cut short): this
    part can't be cut."""
    picture_url: str | None
    """The part as the AI gets it (PNG); None if it can't be cut. Its `v` changes whenever the
    picture does, so a browser never reuses an outdated one."""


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
            parts=[
                AnswerPartOut(
                    page=part.area.page,
                    on_copy=part.version is not None,
                    picture_url=(
                        f"/api/answer-sheets/{answer.sheet.id}/parts/{number}?v={part.version}"
                        if part.version is not None
                        else None
                    ),
                )
                for number, part in enumerate(answer.parts, start=1)
            ],
        )
        for answer in answers
    ]


@router.get(
    path="/answer-sheets/{sheet_id}/parts/{part}",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
def answer_part(sheet_id: int, part: int, session: SessionDep, data_dir: DataDirDep) -> Response:
    """Part `part` (from 1) as a PNG, exactly what the AI gets: cut afresh each time, so it
    always matches the current regions (and is never cached)."""
    picture: Image.Image = answer_sheets.answer_picture(session, data_dir, sheet_id, part)
    png = io.BytesIO()
    picture.save(fp=png, format="PNG")
    return Response(
        content=png.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"}
    )
