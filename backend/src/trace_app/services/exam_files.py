"""Exporting an exam as a TRACE exam file and importing one as a new exam (M8 step 6; the
format is in domain/exam_file.py).

An import is a new exam in setup, like "Copy to course": every rubric arrives as draft 1, the
code is suggested for the course. An uploaded zip is read with limits (size, number of files,
unpacked size) and only `exam.json` and the figures it names are read; every figure must be a
picture whose content matches its file name.
"""

import hashlib
import json
import zipfile
from io import BytesIO
from typing import IO

from pydantic import ValidationError
from sqlalchemy.orm import Session

from trace_app import __version__
from trace_app.db.base import utc_now
from trace_app.db.models.exam import Exam, ExamForm, Exercise, Figure, RubricVersion
from trace_app.domain.exam_file import (
    FIGURES_FOLDER,
    FORMAT,
    JSON_NAME,
    MAX_ENTRIES,
    MAX_FILE_BYTES,
    MAX_UNPACKED_BYTES,
    SUFFIX,
    VERSION,
    ExamEntry,
    ExamFile,
    ExerciseEntry,
    FigureEntry,
    FormEntry,
)
from trace_app.domain.exam_settings import ExamSettings, as_language
from trace_app.domain.figures import ImageInfo, ImageRejectedError, inspect_image
from trace_app.domain.json import json_of
from trace_app.domain.rubric import Rubric, new_rubric
from trace_app.services import audit
from trace_app.services.errors import ConflictError
from trace_app.services.exams import create_exam_from, get_exam
from trace_app.storage import figure_files
from trace_app.storage.data_dir import DataDir

# ---- Export ---------------------------------------------------------------------------------


def export_exam(session: Session, data_dir: DataDir, exam_id: int) -> tuple[str, bytes]:
    """The exam's file name and the file: any exam, in any state. Each exercise with its newest
    rubric (draft or confirmed). A figure whose picture is missing is left out."""
    exam: Exam = get_exam(session, exam_id)
    pictures: dict[str, bytes] = {}
    forms: list[FormEntry] = []
    for form in exam.forms:
        exercises: list[ExerciseEntry] = []
        for exercise in form.exercises:
            figures: list[FigureEntry] = []
            for figure in exercise.figures:
                path = figure_files.find(data_dir, figure.file_name)
                if path is None or not path.is_file():
                    continue
                pictures[figure.file_name] = path.read_bytes()
                figures.append(
                    FigureEntry(
                        name=figure.name,
                        file=figure.file_name,
                        pixel_ratio=2 if figure.pixel_ratio == 2 else 1,
                    )
                )
            newest: RubricVersion | None = (
                exercise.rubric_versions[-1] if exercise.rubric_versions else None
            )
            exercises.append(
                ExerciseEntry(
                    label=exercise.label,
                    title=exercise.title,
                    task=exercise.task,
                    max_points=exercise.max_points,
                    point_step=exercise.point_step,
                    sample_solution=exercise.sample_solution,
                    rubric=None if newest is None else Rubric.model_validate(obj=newest.rubric),
                    figures=figures,
                )
            )
        forms.append(FormEntry(label=form.label, exercises=exercises))
    content = ExamFile(
        format="trace-exam",
        version=VERSION,
        exported_at=utc_now().isoformat(timespec="seconds"),
        trace_version=__version__,
        exam=ExamEntry(
            title=exam.title,
            exam_date=exam.exam_date,
            language="en" if exam.language == "en" else "de",
            exam_code=exam.exam_code,
            mode="variants" if exam.mode == "variants" else "class",
            settings=exam.settings,
            grade_scale=exam.grade_scale,
            forms=forms,
        ),
    )
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, mode="w") as archive:
        archive.writestr(
            JSON_NAME, content.model_dump_json(indent=2), compress_type=zipfile.ZIP_DEFLATED
        )
        for name, data in sorted(pictures.items()):  # already compressed pictures
            archive.writestr(f"{FIGURES_FOLDER}/{name}", data, compress_type=zipfile.ZIP_STORED)
    audit.record(session, entity=exam, action="exported", payload={"figures": len(pictures)})
    session.commit()
    return f"{exam.exam_code}{SUFFIX}", buffer.getvalue()


# ---- Import ---------------------------------------------------------------------------------


def import_exam(session: Session, data_dir: DataDir, course_id: int, data: bytes) -> Exam:
    """A new exam in setup in `course_id` from a TRACE exam file. 409 `exam_file_invalid`,
    `exam_file_newer` or `exam_file_too_large`; like a new exam, 409 while the course's class
    or module is archived."""
    content, pictures = read_exam_file(data)
    entry: ExamEntry = content.exam
    language = as_language(entry.language)
    forms: list[ExamForm] = []
    for form_entry in entry.forms:
        form = ExamForm(
            kind="class" if form_entry.label is None else "variant", label=form_entry.label
        )
        for position, exercise_entry in enumerate(form_entry.exercises, start=1):
            exercise = Exercise(
                position=position,
                label=exercise_entry.label,
                title=exercise_entry.title or None,
                task=exercise_entry.task,
                max_points=exercise_entry.max_points,
                point_step=exercise_entry.point_step,
                sample_solution=exercise_entry.sample_solution,
            )
            rubric: Rubric = exercise_entry.rubric or new_rubric(language=language)
            exercise.rubric_versions.append(
                RubricVersion(version=1, rubric=json_of(model=rubric), origin="structured")
            )
            for figure_entry in exercise_entry.figures:
                exercise.figures.append(_figure(data_dir, figure_entry, pictures))
            form.exercises.append(exercise)
        forms.append(form)
    return create_exam_from(
        session,
        course_id,
        exam=Exam(
            title=entry.title,
            exam_date=entry.exam_date,
            language=language,
            mode=entry.mode,
            # Only the settings this TRACE knows: a file may hold some it has dropped since.
            settings={k: v for k, v in entry.settings.items() if k in ExamSettings.model_fields},
            grade_scale=entry.grade_scale,
        ),
        forms=forms,
        exam_code=None,
        payload={"from_file": entry.exam_code or True},
    )


def read_exam_file(data: bytes) -> tuple[ExamFile, dict[str, bytes]]:
    """The checked content and the pictures it names, by file name."""
    if len(data) > MAX_FILE_BYTES:
        raise _too_large()
    try:
        archive = zipfile.ZipFile(BytesIO(data))
    except zipfile.BadZipFile as error:
        raise _invalid("This isn't a TRACE exam file (not a zip archive)") from error
    with archive:
        infos: list[zipfile.ZipInfo] = archive.infolist()
        if len(infos) > MAX_ENTRIES:
            raise _invalid("The file holds too many files")
        if sum(info.file_size for info in infos) > MAX_UNPACKED_BYTES:
            raise _too_large()
        by_name: dict[str, zipfile.ZipInfo] = {info.filename: info for info in infos}
        if JSON_NAME not in by_name:
            raise _invalid(f"This isn't a TRACE exam file (no {JSON_NAME})")
        content: ExamFile = _content(_read(archive, by_name[JSON_NAME]))
        return content, _pictures(archive, by_name, content)


def _pictures(
    archive: zipfile.ZipFile, by_name: dict[str, zipfile.ZipInfo], content: ExamFile
) -> dict[str, bytes]:
    """Every figure the exercises name, checked against its file name."""
    pictures: dict[str, bytes] = {}
    figures: list[FigureEntry] = [
        figure
        for form in content.exam.forms
        for exercise in form.exercises
        for figure in exercise.figures
    ]
    for figure in figures:
        info: zipfile.ZipInfo | None = by_name.get(f"{FIGURES_FOLDER}/{figure.file}")
        if info is None:
            raise _invalid(f"The figure {figure.name} is missing from the file")
        picture: bytes = _read(archive, info)
        if hashlib.sha256(picture).hexdigest() != figure.file.split(".")[0]:
            raise _invalid(f"The figure {figure.name} is damaged")
        pictures[figure.file] = picture
    return pictures


def _content(raw: bytes) -> ExamFile:
    try:
        value: object = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise _invalid(f"{JSON_NAME} isn't valid JSON") from error
    if not isinstance(value, dict) or value.get("format") != FORMAT:
        raise _invalid("This isn't a TRACE exam file")
    version: object = value.get("version")
    if isinstance(version, int) and version > VERSION:
        raise ConflictError(
            code="exam_file_newer",
            message=(
                f"This exam file was written by a newer TRACE (format {version}); "
                f"this one reads up to format {VERSION}"
            ),
        )
    try:
        return ExamFile.model_validate(obj=value)
    except ValidationError as error:
        first = error.errors()[0]
        where: str = ".".join(str(part) for part in first["loc"])
        raise _invalid(f"The exam file isn't valid: {where}: {first['msg']}") from error


def _read(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    """At most as much as it says it holds: a damaged or crafted entry can't unpack more."""
    stream: IO[bytes]
    with archive.open(info) as stream:
        data: bytes = stream.read(info.file_size + 1)
    if len(data) > info.file_size or len(data) > MAX_UNPACKED_BYTES:
        raise _invalid("The file is damaged")
    return data


def _figure(data_dir: DataDir, entry: FigureEntry, pictures: dict[str, bytes]) -> Figure:
    data: bytes = pictures[entry.file]
    try:
        info: ImageInfo = inspect_image(data)
    except ImageRejectedError as error:
        raise _invalid(f"The figure {entry.name} can't be used: {error}") from error
    return Figure(
        name=entry.name,
        sha256=figure_files.store(data_dir, data, extension=info.extension),
        media_type=info.media_type,
        width=info.width,
        height=info.height,
        pixel_ratio=entry.pixel_ratio,
        origin="upload",
    )


def _invalid(message: str) -> ConflictError:
    return ConflictError(code="exam_file_invalid", message=message)


def _too_large() -> ConflictError:
    return ConflictError(code="exam_file_too_large", message="The exam file is too large")
