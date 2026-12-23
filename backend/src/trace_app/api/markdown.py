"""/api/markdown: Markdown as HTML for the editor's live preview, and the colors of code
blocks. The same renderer makes the reports, so the preview shows what students will see."""

from fastapi import APIRouter, Response
from pydantic import BaseModel

from trace_app.api.common import Markdown
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.domain import markdown

router = APIRouter(tags=["markdown"], responses=ERROR_RESPONSES)


class MarkdownIn(BaseModel):
    text: Markdown


class MarkdownOut(BaseModel):
    html: str


@router.post(path="/markdown")
def render_markdown(body: MarkdownIn) -> MarkdownOut:
    """Raw HTML in the text stays text; formulas are left for KaTeX in the browser."""
    return MarkdownOut(html=markdown.to_html(text=body.text))


@router.get(path="/markdown/code-styles.css", include_in_schema=False)
def code_styles() -> Response:
    """The colors of code blocks in light and dark mode, loaded by the app's page."""
    return Response(content=markdown.code_styles_css(), media_type="text/css")
