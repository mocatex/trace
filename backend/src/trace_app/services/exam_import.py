"""Use cases of the AI import of exercises (M8 step 5, spec §4.1): upload blank exam material
into a form, read it with the AI (a job), and remove an import with its exercises.

Pass 1 reads the whole material once: each exercise with label, title, task, points, figures,
and a solution or marking scheme printed in the material, word for word. The exercises are
added after the form's own, each marked "Imported: check" until opened; nothing existing
changes. A label that is taken gets the next free number and a note. Where no points are
printed, the AI proposes them (marked until the exercise is saved). Figures on a page are cut
out by TRACE from the AI's rough area. When pass 1 is done, its job starts pass 2: per exercise
a rubric draft, a solution where none is given, and checks of given ones
(services/import_drafts.py).

The uploaded files stay with the import until it is removed or its exam is deleted.
"""

import logging
import re
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import BinaryIO, Final

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.base import utc_now
from trace_app.db.models.exam import Exam, ExamForm, Exercise, Figure
from trace_app.db.models.exercise_import import ExerciseImport
from trace_app.db.models.grading import LLMCall
from trace_app.db.models.job import Job
from trace_app.domain.exam_import import (
    CheckedImport,
    ImportedExercise,
    ImportFigure,
    ImportOutput,
    check_import,
    next_label,
    point_step_for,
    proposed_points,
)
from trace_app.domain.exam_settings import ExamSettings, as_language
from trace_app.domain.figures import (
    ImageInfo,
    ImageRejectedError,
    free_name,
    inspect_image,
    name_from_file,
)
from trace_app.domain.jobs import CANCELLABLE, JobStatus
from trace_app.domain.json import JSONObject
from trace_app.domain.names import clean
from trace_app.domain.rubric import new_rubric
from trace_app.ingestion.exam_material import (
    AI_DPI,
    FIGURE_DPI,
    MAX_FILE_BYTES,
    MAX_FILES,
    MAX_PAGES,
    Box,
    Material,
    MaterialError,
    MaterialFile,
    MaterialPage,
    box_json,
    check_file,
    cut_figure,
    extension_of,
    figure_area,
    file_kind,
    page_picture,
    png,
    read_material,
)
from trace_app.jobs.handler import UsageLimitReachedError
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GraderError,
    GraderUnavailableError,
    UsageLimitError,
)
from trace_app.llm.import_prompting import PageForImport, import_request
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_structure_changeable
from trace_app.services.exercises import start_draft
from trace_app.services.jobs import cancel_job, create_job
from trace_app.storage import figure_files, import_files
from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import FileTooLargeError, copy_atomic

IMPORT_JOB: Final[str] = "exercise_import"
LABEL_MAX_LENGTH: Final[int] = 20
TITLE_MAX_LENGTH: Final[int] = 80
_RUNNING: Final[frozenset[JobStatus]] = frozenset(
    {JobStatus.RUNNING, JobStatus.PAUSING, JobStatus.CANCELLING}
)

logger: logging.Logger = logging.getLogger(name=__name__)


class ImportFailedError(Exception):
    """The AI's result couldn't be used, also on the second try: the job fails with this."""


@dataclass(frozen=True)
class ImportUpload:
    """A file as it arrives: its name and its content (seekable)."""

    name: str
    content: BinaryIO


@dataclass(frozen=True)
class ImportView:
    """An import as the Exercises step shows it."""

    record: ExerciseImport
    job: Job | None
    draft_job: Job | None
    """Of pass 2; None until pass 1 is done."""
    exercise_ids: list[int]


# ---- Upload, list, remove -------------------------------------------------------------------


def start_import(
    session: Session, data_dir: DataDir, form_id: int, files: Sequence[ImportUpload]
) -> ExerciseImport:
    """Store the files and start the job that reads them. All files or none; one import per
    exam at a time. Only while the exam is in setup: it adds exercises."""
    form: ExamForm = _get_form(session, form_id)
    check_structure_changeable(session, exam=form.exam)
    if not files:
        raise ConflictError(code="import_no_files", message="Choose at least one file")
    if len(files) > MAX_FILES:
        raise ConflictError(
            code="import_too_many_files", message=f"At most {MAX_FILES} files per import"
        )
    kinds = [_checked(file_kind, file.name) for file in files]
    running: Job | None = _running_import(session, form.exam_id)
    if running is not None:
        raise ConflictError(
            code="import_running",
            message="Another import of this exam is still running",
            ids=[running.id],
        )
    record = ExerciseImport(form_id=form.id, files=[])
    session.add(instance=record)
    session.flush()  # its id names its folder
    import_id: int = record.id
    try:
        stored: list[JSONObject] = []
        for number, (upload, kind) in enumerate(zip(files, kinds, strict=True), start=1):
            path = data_dir.import_file(import_id, number, extension_of(upload.name))
            try:
                size: int = copy_atomic(path, upload.content, max_bytes=MAX_FILE_BYTES)
            except FileTooLargeError as error:
                raise ConflictError(
                    code="import_file_too_large", message=f"{upload.name}: {error}"
                ) from error
            material = MaterialFile(path=path, name=upload.name, kind=kind)
            pages: int = _checked(check_file, material)
            stored.append({"name": upload.name, "kind": kind, "pages": pages, "bytes": size})
        if sum(int(str(file["pages"])) for file in stored) > MAX_PAGES:
            raise ConflictError(
                code="import_too_many_pages",
                message=f"At most {MAX_PAGES} pages per import",
            )
        job: Job = create_job(
            session, type=IMPORT_JOB, payload={"import_id": import_id}, exam_id=form.exam_id
        )
        session.flush()
        record.files, record.job_id = stored, job.id
        audit.record(
            session,
            entity=record,
            action="created",
            payload={"form_id": form.id, "files": [file["name"] for file in stored]},
        )
        session.commit()
    except BaseException:
        session.rollback()
        import_files.remove_import(data_dir, import_id)
        raise
    return record


def get_imports(session: Session, form_id: int) -> list[ImportView]:
    """The form's imports, the newest first."""
    _get_form(session, form_id)
    records: Sequence[ExerciseImport] = session.scalars(
        statement=select(ExerciseImport)
        .where(ExerciseImport.form_id == form_id)
        .order_by(ExerciseImport.id.desc())
    ).all()
    return [_view(session, record) for record in records]


def get_import(session: Session, import_id: int) -> ImportView:
    return _view(session, _get_import(session, import_id))


def remove_import(session: Session, data_dir: DataDir, import_id: int) -> None:
    """The import with its files and the exercises it created (with their rubrics and
    figures). Its waiting jobs are cancelled; a running one must finish first (409
    `import_running`), so nothing it writes can arrive after the removal."""
    record: ExerciseImport = _get_import(session, import_id)
    check_structure_changeable(session, exam=record.form.exam)
    jobs: list[Job] = [
        job for job in (_job_of(session, record), _draft_job_of(session, record)) if job is not None
    ]
    for job in jobs:
        if job.status in _RUNNING:
            raise ConflictError(
                code="import_running",
                message="The import is still reading the material: wait until it has finished",
                ids=[job.id],
            )
    for job in jobs:
        if job.status in CANCELLABLE:
            cancel_job(session, job.id)
    exercises: Sequence[Exercise] = session.scalars(
        statement=select(Exercise).where(Exercise.import_id == import_id)
    ).all()
    for exercise in exercises:
        audit.record(session, entity=exercise, action="deleted", payload={"label": exercise.label})
        session.delete(instance=exercise)
    audit.record(session, entity=record, action="deleted", payload={"exercises": len(exercises)})
    session.delete(instance=record)
    session.commit()
    import_files.remove_import(data_dir, import_id)


def remove_unused_files(session: Session, data_dir: DataDir) -> int:
    """At startup: delete the folders of imports that no longer exist."""
    return import_files.remove_unused(
        data_dir, import_ids=set(session.scalars(statement=select(ExerciseImport.id)))
    )


# ---- Reading the material (the job) ---------------------------------------------------------


@dataclass(frozen=True)
class _Cut:
    """A figure ready to store; `page` and `box` where it was cut from (None: a Word file's
    picture)."""

    figure: ImportFigure
    data: bytes
    info: ImageInfo
    page: int | None = None
    box: Box | None = None


@dataclass(frozen=True)
class _Read:
    """What one run gathered before it writes anything."""

    output: ImportOutput
    model: str
    figures: list[list[_Cut]]
    """Per exercise, its figures as cut (or taken from a Word file)."""
    notes: list[JSONObject] = field(default_factory=list)


def run_import(
    sessions: sessionmaker[Session], data_dir: DataDir, preparer: GraderBackend, import_id: int
) -> None:
    """Pass 1: read the material with the AI and create the exercises. Nothing is written
    until the AI's result is checked, so a stop meanwhile loses nothing; done once only."""
    with sessions() as session:
        record: ExerciseImport | None = session.get(entity=ExerciseImport, ident=import_id)
        if record is None or record.finished_at is not None:
            return
        exam: Exam = record.form.exam
        exam_id: int = exam.id
        language = as_language(exam.language)
        files: list[MaterialFile] = material_files(data_dir, record)
    material: Material = read_material(files)
    pages: list[PageForImport] = [
        PageForImport(
            picture=png(page_picture(files[page.file], page.index, dpi=AI_DPI)),
            source=_where(files[page.file], page),
            text=page.text,
        )
        for page in material.pages
    ]
    output, model = _ask(
        sessions,
        preparer,
        exam_id,
        build=lambda problems: import_request(
            pages, material.sources, material.pictures, language, problems
        ),
        pages=len(pages),
        pictures=material.picture_numbers,
    )
    read: _Read = _figures(output, model, files, material)
    with sessions() as session:
        record = session.get(entity=ExerciseImport, ident=import_id)
        if record is None or record.finished_at is not None or _cancelled(session, record):
            return
        check_structure_changeable(session, exam=record.form.exam)
        _create(session, data_dir, record, read)
        session.commit()


def material_files(data_dir: DataDir, record: ExerciseImport) -> list[MaterialFile]:
    return [
        MaterialFile(
            path=data_dir.import_file(record.id, number, extension_of(str(file["name"]))),
            name=str(file["name"]),
            kind=file_kind(str(file["name"])),
        )
        for number, file in enumerate(record.files, start=1)
    ]


type _Build = Callable[[Sequence[str]], AiRequest]
"""The request, with the problems of a rejected first result for the second attempt."""


def _ask(
    sessions: sessionmaker[Session],
    preparer: GraderBackend,
    exam_id: int,
    build: _Build,
    pages: int,
    pictures: Collection[int],
) -> tuple[ImportOutput, str]:
    """The AI's checked result; once more if the first try fails (with its problems, if it had
    a result). Every call is stored as it returns."""
    request: AiRequest = build(())
    trouble: str = ""
    for attempt in (1, 2):
        started: float = time.monotonic()
        try:
            reply: GradeReply = preparer.ask(request)
        except UsageLimitError as error:
            raise UsageLimitReachedError(resume_after=error.resume_after) from error
        except GraderUnavailableError:
            raise
        except GraderError as error:
            trouble = str(error) or type(error).__name__
            store_call(sessions, preparer, exam_id, request, started, error=trouble, raw=error.raw)
            request = replace(request, attempt=attempt + 1)
            continue
        checked: CheckedImport = check_import(reply.output, pages=pages, pictures=pictures)
        trouble = "; ".join(checked.problems)
        store_call(
            sessions, preparer, exam_id, request, started, reply=reply, problems=trouble or None
        )
        if checked.output is not None:
            return checked.output, reply.model
        request = build(checked.problems)
    raise ImportFailedError(f"The AI's result couldn't be used: {trouble}")


def store_call(
    sessions: sessionmaker[Session],
    preparer: GraderBackend,
    exam_id: int,
    request: AiRequest,
    started: float,
    reply: GradeReply | None = None,
    problems: str | None = None,
    error: str | None = None,
    raw: str | None = None,
) -> None:
    """Stored at once, in its own transaction: a call made is never lost."""
    call = LLMCall(
        exam_id=exam_id,
        purpose=request.purpose,
        backend=preparer.name,
        model=reply.model if reply is not None else None,
        prompt_version=request.prompt_version,
        attempt=request.attempt,
        pseudonyms=[],
        request=request.record(),
        response_raw=reply.raw if reply is not None else raw,
        usage=reply.usage.record() if reply is not None else None,
        status=_status(reply, problems),
        error=error or problems,
        duration_ms=round((time.monotonic() - started) * 1000),
    )
    with sessions() as session:
        session.add(instance=call)
        session.commit()


def _status(reply: GradeReply | None, problems: str | None) -> str:
    if reply is None:
        return "error"
    return "ok" if problems is None else "invalid"


def _figures(
    output: ImportOutput, model: str, files: Sequence[MaterialFile], material: Material
) -> _Read:
    """Each figure cut from its page (each page rendered once), or taken from its Word file.
    One that can't be used is left out with a note."""
    rendered: dict[int, Image.Image] = {}
    pictures = {picture.number: picture for picture in material.pictures}
    notes: list[JSONObject] = []
    found: list[list[_Cut]] = []
    for exercise in output.exercises:
        figures: list[_Cut] = []
        for figure in exercise.figures:
            try:
                if figure.picture:
                    data: bytes = pictures[figure.picture].data
                    cut = _Cut(figure, data, inspect_image(data))
                else:
                    page: MaterialPage = material.pages[figure.page - 1]
                    if figure.page not in rendered:
                        rendered[figure.page] = page_picture(
                            files[page.file], page.index, dpi=FIGURE_DPI
                        )
                    box = Box(figure.box.left, figure.box.top, figure.box.right, figure.box.bottom)
                    area: Box = figure_area(rendered[figure.page], box)
                    data = png(cut_figure(rendered[figure.page], box))
                    # Shown at half its pixel size, about as large as printed.
                    info: ImageInfo = replace(inspect_image(data), pixel_ratio=2)
                    cut = _Cut(figure, data, info, page=figure.page, box=area)
            except ImageRejectedError as error:
                logger.warning("Import figure %s left out: %s", figure.name, error)
                notes.append(
                    {"code": "figure_left_out", "label": exercise.label, "name": figure.name}
                )
                continue
            figures.append(cut)
        found.append(figures)
    return _Read(output=output, model=model, figures=found, notes=notes)


def _create(session: Session, data_dir: DataDir, record: ExerciseImport, read: _Read) -> None:
    """The exercises after the form's own, with their figures and an empty rubric draft."""
    form: ExamForm = record.form
    exam_step: Decimal = ExamSettings.model_validate(obj=form.exam.settings).point_step
    language = as_language(form.exam.language)
    taken: set[str] = {exercise.label for exercise in form.exercises}
    position: int = max((exercise.position for exercise in form.exercises), default=0)
    notes: list[JSONObject] = [
        {"code": "ai", "text": note.strip()} for note in read.output.notes if note.strip()
    ]
    found: list[JSONObject] = []
    for item, figures in zip(read.output.exercises, read.figures, strict=True):
        label: str = _label(item, taken, notes)
        taken.add(label)
        position += 1
        exercise: Exercise = _exercise(item, label, position, exam_step, record.id)
        form.exercises.append(exercise)
        _add_figures(data_dir, exercise, figures)
        start_draft(session, exercise, new_rubric(language=language), origin="structured")
        session.flush()
        audit.record(
            session,
            entity=exercise,
            action="created",
            payload={"label": label, "max_points": float(exercise.max_points), "import": record.id},
        )
        found.append(
            {"exercise_id": exercise.id, "pages": list(item.pages), "rubric_text": item.rubric_text}
        )
    record.found = found
    record.notes = notes + read.notes
    record.model = read.model
    record.finished_at = utc_now()


def _label(item: ImportedExercise, taken: set[str], notes: list[JSONObject]) -> str:
    """As printed, or the next free number (with a note if the printed one is taken)."""
    label: str = clean(text=item.label)[:LABEL_MAX_LENGTH]
    if label and label not in taken:
        return label
    free: str = next_label(taken)
    if label:
        notes.append({"code": "label_taken", "label": label, "now": free})
    return free


def _exercise(
    item: ImportedExercise, label: str, position: int, exam_step: Decimal, import_id: int
) -> Exercise:
    if item.points_printed:
        points: Decimal = item.max_points
        step: Decimal = point_step_for(points, exam_step)
    else:
        step = exam_step
        points = proposed_points(item.max_points, step)
    return Exercise(
        position=position,
        label=label,
        title=clean(text=item.title)[:TITLE_MAX_LENGTH] or None,
        task=item.task.strip(),
        max_points=points,
        point_step=step,
        sample_solution=item.sample_solution.strip(),
        import_id=import_id,
        needs_check=True,
        points_by_ai=not item.points_printed,
        ai_draft="waiting",
    )


def _add_figures(data_dir: DataDir, exercise: Exercise, figures: Sequence[_Cut]) -> None:
    """Named as the AI named them, made valid and unique; the texts follow a changed name."""
    names: set[str] = set()
    for cut in figures:
        figure, info = cut.figure, cut.info
        name: str = free_name(name_from_file(figure.name), taken=names)
        names.add(name)
        if name != figure.name:
            exercise.task = _renamed(exercise.task, old=figure.name, new=name)
        picture = Figure(
            name=name,
            sha256=figure_files.store(data_dir, cut.data, extension=info.extension),
            origin="imported",
            media_type=info.media_type,
            width=info.width,
            height=info.height,
            pixel_ratio=info.pixel_ratio,
            source_page=cut.page,
            source_box=None if cut.box is None else box_json(cut.box),
        )
        exercise.figures.append(picture)


def _renamed(text: str, old: str, new: str) -> str:
    return re.sub(
        pattern=r"\(<?figure:" + re.escape(old) + r">?\)",
        repl=f"(figure:{new})",
        string=text,
        flags=re.IGNORECASE,
    )


# ---- Helpers --------------------------------------------------------------------------------


def _get_form(session: Session, form_id: int) -> ExamForm:
    form: ExamForm | None = session.get(entity=ExamForm, ident=form_id)
    if form is None:
        raise NotFoundError(what="form", id=form_id)
    return form


def _get_import(session: Session, import_id: int) -> ExerciseImport:
    record: ExerciseImport | None = session.get(entity=ExerciseImport, ident=import_id)
    if record is None:
        raise NotFoundError(what="import", id=import_id)
    return record


def _view(session: Session, record: ExerciseImport) -> ImportView:
    exercise_ids: list[int] = list(
        session.scalars(
            statement=select(Exercise.id)
            .where(Exercise.import_id == record.id)
            .order_by(Exercise.position)
        )
    )
    return ImportView(
        record=record,
        job=_job_of(session, record),
        draft_job=_draft_job_of(session, record),
        exercise_ids=exercise_ids,
    )


def _job_of(session: Session, record: ExerciseImport) -> Job | None:
    return None if record.job_id is None else session.get(entity=Job, ident=record.job_id)


def _draft_job_of(session: Session, record: ExerciseImport) -> Job | None:
    if record.draft_job_id is None:
        return None
    return session.get(entity=Job, ident=record.draft_job_id)


def _running_import(session: Session, exam_id: int) -> Job | None:
    return session.scalars(
        statement=select(Job).where(
            Job.type == IMPORT_JOB, Job.exam_id == exam_id, Job.status.in_(CANCELLABLE)
        )
    ).first()


def _cancelled(session: Session, record: ExerciseImport) -> bool:
    """Cancelled while the AI was reading: its result is dropped."""
    job: Job | None = _job_of(session, record)
    return job is not None and job.status in {JobStatus.CANCELLING, JobStatus.CANCELLED}


def _checked[**P, T](read: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
    """`read`, with a file TRACE can't use as a 409 for the API."""
    try:
        return read(*args, **kwargs)
    except MaterialError as error:
        raise ConflictError(code=error.code, message=str(error)) from error


def _where(file: MaterialFile, page: MaterialPage) -> str:
    if file.kind == "pdf":
        return f'From "{file.name}", page {page.index + 1}.'
    return f'The screenshot "{file.name}".'
