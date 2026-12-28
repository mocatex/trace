"""/api/figure-files: the pictures of figures, and how figures appear in exercises. The
routes that change figures are in api/exercises.py, next to their exercise."""

from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from fastapi import APIRouter, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, computed_field

from trace_app.api.deps import DataDirDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.domain.markdown import FigureImage
from trace_app.storage import figure_files

router = APIRouter(tags=["figures"], responses=ERROR_RESPONSES)

FILES_PATH = "/api/figure-files"


class FigureOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    """Placed in a text as `![…](figure:<name>)`."""
    file_name: str
    media_type: Literal["image/png", "image/jpeg", "image/webp"]
    width: int
    """Pixels."""
    height: int
    pixel_ratio: int
    """2: a Retina screenshot, shown at half its pixel size."""
    origin: Literal["upload", "pasted", "imported"]
    placed: bool
    """False: no text places it, so it's shown at the end of the task."""
    recuttable: bool = False
    """Cut from a page of its exercise's import: it can be cut again from that page."""
    updated_at: datetime

    @computed_field
    @property
    def url(self) -> str:
        return f"{FILES_PATH}/{self.file_name}"


class _Figure(Protocol):
    """What `figure_images` needs: a Figure row or a FigureOut."""

    @property
    def name(self) -> str: ...
    @property
    def file_name(self) -> str: ...
    @property
    def width(self) -> int: ...
    @property
    def height(self) -> int: ...
    @property
    def pixel_ratio(self) -> int: ...


def figure_images(figures: Iterable[_Figure]) -> Mapping[str, FigureImage]:
    """For the Markdown renderer: each figure's address and size on screen, by name."""
    return {
        figure.name: FigureImage(
            src=f"{FILES_PATH}/{figure.file_name}",
            width=max(1, figure.width // figure.pixel_ratio),
            height=max(1, figure.height // figure.pixel_ratio),
        )
        for figure in figures
    }


@router.get(path="/figure-files/{file_name}", include_in_schema=False)
def figure_file(file_name: str, data_dir: DataDirDep) -> Response:
    """A picture by its content's SHA-256, e.g. ".../3f2a….png". The address changes with
    the content, so browsers may keep it forever."""
    path: Path | None = figure_files.find(data_dir, file_name)
    if path is None:
        return Response(status_code=404)
    return FileResponse(
        path=path,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
