"""/api/markdown: Markdown as HTML for the editor's live preview, and the colors of code
blocks. The same renderer makes the reports, so the preview shows what students will see."""

from collections.abc import Mapping

from fastapi import APIRouter, Response
from pydantic import BaseModel

from trace_app.api.common import Markdown
from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.figures import figure_images
from trace_app.db.models.exam import Exercise
from trace_app.domain import markdown
from trace_app.domain.markdown import FigureImage
from trace_app.services.exercises import get_exercise

router = APIRouter(tags=["markdown"], responses=ERROR_RESPONSES)


class MarkdownIn(BaseModel):
    text: Markdown
    exercise_id: int | None = None
    """Whose figures `figure:<name>` shows; without one, figures show as missing."""


class MarkdownOut(BaseModel):
    html: str


@router.post(path="/markdown")
def render_markdown(body: MarkdownIn, session: SessionDep) -> MarkdownOut:
    """Raw HTML in the text stays text; formulas are left for KaTeX in the browser."""
    exercise: Exercise | None = (
        None if body.exercise_id is None else get_exercise(session, body.exercise_id)
    )
    figures: Mapping[str, FigureImage] = figure_images(
        figures=exercise.figures if exercise is not None else ()
    )
    return MarkdownOut(html=markdown.to_html(text=body.text, figures=figures))


@router.get(path="/markdown/code-styles.css", include_in_schema=False)
def code_styles() -> Response:
    """The colors of code blocks in light and dark mode, loaded by the app's page."""
    return Response(content=markdown.code_styles_css(), media_type="text/css")
