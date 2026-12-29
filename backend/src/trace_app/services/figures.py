"""Use cases for an exercise's figures (spec §4.1); they change only while the exam is in
setup.

The picture is saved to disk before its row; if the row can't be saved after all, the file
stays unused until the next start removes it (`remove_unused_files`).
"""

from collections.abc import Sequence
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exercise, Figure
from trace_app.domain.figures import (
    FALLBACK_NAME,
    ImageInfo,
    ImageRejectedError,
    clean_name,
    free_name,
    inspect_image,
    name_from_file,
    rename_references,
    valid_name,
)
from trace_app.services import audit
from trace_app.services.batch import delete_all_or_nothing, get_all
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_form_content_changeable
from trace_app.services.exercises import get_exercise
from trace_app.storage import figure_files
from trace_app.storage.data_dir import DataDir

type Origin = Literal["upload", "pasted"]


def add_figure(
    session: Session,
    data_dir: DataDir,
    exercise_id: int,
    data: bytes,
    file_name: str | None,
    origin: Origin,
) -> Figure:
    """A new figure, named after the file (a pasted picture: fig-1, fig-2, …)."""
    exercise: Exercise = get_exercise(session, exercise_id)
    check_form_content_changeable(session, form=exercise.form)
    info: ImageInfo = _inspect(data)
    wanted: str = (
        name_from_file(file_name) if origin == "upload" and file_name is not None else FALLBACK_NAME
    )
    figure = Figure(
        name=free_name(wanted, taken={f.name for f in exercise.figures}),
        sha256=figure_files.store(data_dir, data, extension=info.extension),
        origin=origin,
    )
    _set_picture(figure, info)
    exercise.figures.append(figure)
    audit.record(session, entity=figure, action="created", payload={"name": figure.name})
    session.commit()
    return figure


def rename_figure(session: Session, figure_id: int, name: str) -> Exercise:
    """Texts that place the figure follow the new name."""
    figure: Figure = _get_changeable(session, figure_id)
    exercise: Exercise = figure.exercise
    new: str = clean_name(name)
    if not valid_name(new):
        raise ConflictError(code="figure_name_invalid", message=f"invalid figure name {name!r}")
    if any(other.name == new for other in exercise.figures if other is not figure):
        raise ConflictError(code="figure_name_taken", message=f"figure name {new!r} is taken")
    old: str = figure.name
    if new != old:
        exercise.task = rename_references(text=exercise.task, old=old, new=new)
        exercise.sample_solution = rename_references(
            text=exercise.sample_solution, old=old, new=new
        )
        figure.name = new
        audit.record(session, entity=figure, action="renamed", payload={"from": old, "to": new})
        session.commit()
    return get_exercise(session, exercise.id)


def replace_picture(session: Session, data_dir: DataDir, figure_id: int, data: bytes) -> Exercise:
    """Same name, so the texts show the new picture where they showed the old one."""
    figure: Figure = _get_changeable(session, figure_id)
    info: ImageInfo = _inspect(data)
    figure.sha256 = figure_files.store(data_dir, data, extension=info.extension)
    figure.origin = "upload"
    _set_picture(figure, info)
    audit.record(session, entity=figure, action="replaced", payload={"name": figure.name})
    session.commit()
    return get_exercise(session, figure.exercise_id)


def delete_figures(session: Session, figure_ids: Sequence[int]) -> None:
    """All of them or none. Texts that place them show a "missing figure" note instead."""
    figures: list[Figure] = get_all(session, model=Figure, ids=figure_ids, what="figure")
    for figure in figures:
        check_form_content_changeable(session, form=figure.exercise.form)
    delete_all_or_nothing(
        session,
        rows=figures,
        payload=lambda figure: {"name": figure.name},
        blocked=lambda ids: ConflictError(  # nothing refers to figures yet
            code="figure_in_use", message="These figures can't be deleted", ids=ids
        ),
    )


def remove_unused_files(session: Session, data_dir: DataDir) -> int:
    """Delete the picture files no figure uses any more; run at startup."""
    used: set[str] = set(session.scalars(statement=select(Figure.sha256).distinct()))
    return figure_files.remove_unused(data_dir, used=used)


def _get_changeable(session: Session, figure_id: int) -> Figure:
    figure: Figure | None = session.get(entity=Figure, ident=figure_id)
    if figure is None:
        raise NotFoundError(what="figure", id=figure_id)
    check_form_content_changeable(session, form=figure.exercise.form)
    return figure


def _inspect(data: bytes) -> ImageInfo:
    try:
        return inspect_image(data)
    except ImageRejectedError as error:
        raise ConflictError(code=error.code, message=str(error)) from error


def _set_picture(figure: Figure, info: ImageInfo) -> None:
    figure.media_type = info.media_type
    figure.width = info.width
    figure.height = info.height
    figure.pixel_ratio = info.pixel_ratio
