"""Cutting an imported figure again from its page (M8 step 5c, spec §4.1): the teacher sees
the page of the exam material with the area the figure was cut from, moves or redraws it, and
TRACE cuts the figure again. Found only by the figure's id, never by a path from the browser."""

from dataclasses import dataclass, replace

from PIL import Image
from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exercise, Figure
from trace_app.db.models.exercise_import import ExerciseImport
from trace_app.domain.figures import ImageInfo, ImageRejectedError, inspect_image
from trace_app.ingestion.exam_material import (
    FIGURE_DPI,
    Box,
    MaterialFile,
    MaterialPage,
    box_json,
    box_of,
    cut_area,
    drawn_area,
    material_pages,
    page_picture,
    png,
)
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exam_import import material_files
from trace_app.services.exams import check_form_content_changeable
from trace_app.services.exercises import get_exercise
from trace_app.storage import figure_files
from trace_app.storage.data_dir import DataDir

SHOWN_DPI: int = 110
"""The page as the teacher draws on it: sharp enough on a large screen, quick to render."""
MIN_SIZE: float = 0.01
"""Of the page's width and height, as in the region editor."""


@dataclass(frozen=True)
class FigureSource:
    page: int
    """From 1, over all pages of the import's files."""
    box: Box
    page_count: int


def get_source(session: Session, data_dir: DataDir, figure_id: int) -> FigureSource:
    figure, files = _source(session, data_dir, figure_id)
    page, box = figure.source_page, figure.source_box
    if page is None or box is None:  # never: _source checked it
        raise NotFoundError(what="figure", id=figure_id)
    return FigureSource(
        page=page,
        box=box_of(box),
        page_count=len(material_pages(files)),
    )


def source_page(session: Session, data_dir: DataDir, figure_id: int, page: int) -> bytes:
    """A page of the figure's import, as a PNG to draw on."""
    _, files = _source(session, data_dir, figure_id)
    return png(_render(files, page, dpi=SHOWN_DPI))


def recut(session: Session, data_dir: DataDir, figure_id: int, page: int, box: Box) -> Exercise:
    """The figure cut again from `page` as drawn (its white margins trimmed). Same name, so the
    texts show the new picture where they showed the old one."""
    figure, files = _source(session, data_dir, figure_id)
    check_form_content_changeable(session, form=figure.exercise.form)
    if not box.valid() or box.right - box.left < MIN_SIZE or box.bottom - box.top < MIN_SIZE:
        raise ConflictError(code="figure_area_invalid", message="This area can't be cut")
    rendered: Image.Image = _render(files, page, dpi=FIGURE_DPI)
    area: Box = drawn_area(rendered, box)
    data: bytes = png(cut_area(rendered, area))
    try:
        # Shown at half its pixel size, about as large as printed (as at the import).
        info: ImageInfo = replace(inspect_image(data), pixel_ratio=2)
    except ImageRejectedError as error:
        raise ConflictError(code=error.code, message=str(error)) from error
    figure.sha256 = figure_files.store(data_dir, data, extension=info.extension)
    figure.media_type = info.media_type
    figure.width = info.width
    figure.height = info.height
    figure.pixel_ratio = info.pixel_ratio
    figure.source_page = page
    figure.source_box = box_json(area)
    audit.record(
        session, entity=figure, action="recut", payload={"name": figure.name, "page": page}
    )
    session.commit()
    return get_exercise(session, figure.exercise_id)


def _source(
    session: Session, data_dir: DataDir, figure_id: int
) -> tuple[Figure, list[MaterialFile]]:
    figure: Figure | None = session.get(entity=Figure, ident=figure_id)
    if figure is None:
        raise NotFoundError(what="figure", id=figure_id)
    record: ExerciseImport | None = (
        session.get(entity=ExerciseImport, ident=figure.exercise.import_id)
        if figure.recuttable and figure.exercise.import_id is not None
        else None
    )
    if record is None:
        raise ConflictError(
            code="figure_without_source", message="This figure wasn't cut from an imported page"
        )
    return figure, material_files(data_dir, record)


def _render(files: list[MaterialFile], page: int, dpi: int) -> Image.Image:
    pages: list[MaterialPage] = material_pages(files)
    if not 1 <= page <= len(pages):
        raise ConflictError(code="figure_page_invalid", message="The import has no such page")
    found: MaterialPage = pages[page - 1]
    return page_picture(files[found.file], found.index, dpi=dpi)
