"""Pass 2 of the AI import of exercises (M8 step 5a.2, spec §4.1): per imported exercise one
AI call (a job item) that drafts its rubric, writes a sample solution where none is given and
checks what is given.

Given material is never changed. What the AI finds in it becomes a note on the exercise, with
its fix to apply (services/exercise_notes.py). A written solution is marked "Written by the
AI" until it is changed. Nothing the teacher did meanwhile is overwritten: a rubric or solution
they changed while the AI worked stays, and the AI's version becomes a note.

An exercise whose call fails twice is marked failed and the job goes on; `redo_drafts` tries
the failed ones again.
"""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.exam import Exercise, ExerciseNote, RubricVersion
from trace_app.db.models.exercise_import import ExerciseImport
from trace_app.db.models.job import Job
from trace_app.domain.exam_settings import Language, as_language
from trace_app.domain.import_drafts import CheckedDraft, Draft, DraftNote, Given, check_draft
from trace_app.domain.jobs import CANCELLABLE, JobStatus
from trace_app.domain.json import JSONObject, json_of
from trace_app.domain.rubric import new_rubric
from trace_app.ingestion.exam_material import AI_DPI, Material, page_picture, png, read_material
from trace_app.jobs.handler import UsageLimitReachedError
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GraderError,
    GraderUnavailableError,
    UsageLimitError,
)
from trace_app.llm.import_prompting import (
    ExerciseForDraft,
    FigureForDraft,
    draft_request,
)
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exam_import import material_files, store_call
from trace_app.services.exams import check_content_changeable
from trace_app.services.jobs import create_job
from trace_app.storage import figure_files
from trace_app.storage.data_dir import DataDir

IMPORT_DRAFT_JOB: Final[str] = "exercise_import_draft"

KEPT: Final[dict[str, dict[Language, str]]] = {
    "rubric": {
        "de": (
            "Die KI hat einen Bewertungsraster entworfen. Du hattest den Raster inzwischen "
            "selbst geändert, darum ist er nicht übernommen."
        ),
        "en": (
            "The AI drafted a rubric. You had changed the rubric meanwhile, so it wasn't put in."
        ),
    },
    "solution": {
        "de": (
            "Die KI hat eine Musterlösung geschrieben. Du hattest inzwischen selbst eine "
            "eingetragen, darum ist sie nicht übernommen."
        ),
        "en": (
            "The AI wrote a sample solution. You had entered one meanwhile, so it wasn't put in."
        ),
    },
}
"""TRACE's own notes, in the exam's language like the AI's."""

WRITTEN: Final[dict[Language, str]] = {
    "de": (
        "Es war keine Musterlösung gegeben: die KI schlägt diese vor. Prüfe sie, bevor du sie "
        "übernimmst."
    ),
    "en": "No sample solution was given: the AI suggests this one. Check it before applying it.",
}
"""The note that carries a sample solution the AI wrote."""

logger: logging.Logger = logging.getLogger(name=__name__)


# ---- Starting -------------------------------------------------------------------------------


def start_drafts(session: Session, record: ExerciseImport) -> Job | None:
    """The job of pass 2 for the import's exercises waiting for it; None if none waits. The
    caller commits."""
    if not waiting_exercises(session, record.id):
        return None
    job: Job = create_job(
        session,
        type=IMPORT_DRAFT_JOB,
        payload={"import_id": record.id},
        exam_id=record.form.exam_id,
    )
    session.flush()
    record.draft_job_id = job.id
    return job


def redo_drafts(session: Session, import_id: int) -> ExerciseImport:
    """Pass 2 again for the import's exercises whose call failed, or that still wait because
    their job was cancelled."""
    record: ExerciseImport | None = session.get(entity=ExerciseImport, ident=import_id)
    if record is None:
        raise NotFoundError(what="import", id=import_id)
    check_content_changeable(session, exam=record.form.exam)
    job: Job | None = draft_job(session, record)
    if job is not None and job.status in CANCELLABLE:
        raise ConflictError(
            code="import_running",
            message="The rubric drafts of this import are still being written",
            ids=[job.id],
        )
    failed: Sequence[Exercise] = session.scalars(
        statement=select(Exercise).where(
            Exercise.import_id == import_id, Exercise.ai_draft.in_(("failed", "waiting"))
        )
    ).all()
    if not failed:
        raise ConflictError(
            code="import_nothing_to_redo",
            message="Every exercise of this import has its rubric draft",
        )
    for exercise in failed:
        exercise.ai_draft = "waiting"
    start_drafts(session, record)
    audit.record(session, entity=record, action="drafts_redone", payload={"exercises": len(failed)})
    session.commit()
    return record


def waiting_exercises(session: Session, import_id: int) -> list[int]:
    return list(
        session.scalars(
            statement=select(Exercise.id)
            .where(Exercise.import_id == import_id, Exercise.ai_draft == "waiting")
            .order_by(Exercise.position)
        )
    )


def draft_job(session: Session, record: ExerciseImport) -> Job | None:
    return (
        None if record.draft_job_id is None else session.get(entity=Job, ident=record.draft_job_id)
    )


# ---- One exercise (a job item) --------------------------------------------------------------


@dataclass(frozen=True)
class _Request:
    """What the call needs, gathered before it."""

    exam_id: int
    item: ExerciseForDraft
    figures: list[FigureForDraft]
    pages: list[tuple[int, bytes]]
    given: Given


def draft_exercise(
    sessions: sessionmaker[Session], data_dir: DataDir, preparer: GraderBackend, exercise_id: int
) -> None:
    """Draft one exercise's rubric (and solution) and check it. Nothing is written until the
    AI is done; done once only."""
    request: _Request | None = _gather(sessions, data_dir, exercise_id)
    if request is None:
        return
    draft: Draft | None = _ask(
        sessions,
        preparer,
        request.exam_id,
        build=lambda problems: draft_request(
            request.item, request.figures, request.pages, request.given.language, problems
        ),
        given=request.given,
    )
    with sessions() as session:
        exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
        if exercise is None or exercise.ai_draft != "waiting" or _cancelled(session, exercise):
            return
        check_content_changeable(session, exam=exercise.form.exam)
        if draft is None:
            logger.warning("Import: no rubric draft for exercise %d", exercise_id)
            exercise.ai_draft = "failed"
        else:
            _put(session, exercise, draft, request.given.language)
            exercise.ai_draft = "done"
        session.commit()


def _gather(
    sessions: sessionmaker[Session], data_dir: DataDir, exercise_id: int
) -> _Request | None:
    with sessions() as session:
        exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
        if exercise is None or exercise.ai_draft != "waiting" or exercise.import_id is None:
            return None
        record: ExerciseImport | None = session.get(entity=ExerciseImport, ident=exercise.import_id)
        if record is None:
            return None
        found: JSONObject = next(
            (entry for entry in record.found if entry.get("exercise_id") == exercise_id), {}
        )
        numbers: list[int] = [int(str(n)) for n in _list(found.get("pages"))]
        scheme: str = str(found.get("rubric_text") or "").strip()
        solution: str = exercise.sample_solution.strip()
        language: Language = as_language(exercise.form.exam.language)
        item = ExerciseForDraft(
            label=exercise.label,
            task=exercise.task,
            max_points=exercise.max_points,
            point_step=exercise.point_step,
            points_proposed=exercise.points_by_ai,
            sample_solution=solution,
            marking_scheme=scheme,
        )
        figures: list[FigureForDraft] = []
        for figure in exercise.figures:
            path = figure_files.find(data_dir, figure.file_name)
            if path is not None:
                figures.append(FigureForDraft(figure.name, figure.media_type, path.read_bytes()))
        files = material_files(data_dir, record)
        given = Given(
            max_points=exercise.max_points,
            point_step=exercise.point_step,
            language=language,
            solution=bool(solution),
            marking_scheme=bool(scheme),
        )
        exam_id: int = exercise.form.exam_id
    material: Material = read_material(files)
    pages: list[tuple[int, bytes]] = []
    for number in sorted(set(numbers)):
        if 1 <= number <= len(material.pages):
            page = material.pages[number - 1]
            pages.append((number, png(page_picture(files[page.file], page.index, dpi=AI_DPI))))
    return _Request(exam_id=exam_id, item=item, figures=figures, pages=pages, given=given)


def _list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


type _Build = Callable[[Sequence[str]], AiRequest]


def _ask(
    sessions: sessionmaker[Session],
    preparer: GraderBackend,
    exam_id: int,
    build: _Build,
    given: Given,
) -> Draft | None:
    """The AI's draft; once more if the first try fails or its own rubric has problems (with
    them). A usable second result is taken even with problems left in its rubric. None if no
    try gave a usable result. Every call is stored as it returns."""
    request: AiRequest = build(())
    usable: Draft | None = None
    for attempt in (1, 2):
        started: float = time.monotonic()
        try:
            reply: GradeReply = preparer.ask(request)
        except UsageLimitError as error:
            raise UsageLimitReachedError(resume_after=error.resume_after) from error
        except GraderUnavailableError:
            raise
        except GraderError as error:
            trouble: str = str(error) or type(error).__name__
            store_call(sessions, preparer, exam_id, request, started, error=trouble, raw=error.raw)
            request = replace(request, attempt=attempt + 1)
            continue
        checked: CheckedDraft = check_draft(reply.output, given)
        problems: str = "; ".join(checked.problems)
        store_call(
            sessions, preparer, exam_id, request, started, reply=reply, problems=problems or None
        )
        if checked.draft is not None and not checked.problems:
            return checked.draft
        usable = checked.draft or usable
        request = build(checked.problems)
    return usable


def _put(session: Session, exercise: Exercise, draft: Draft, language: Language) -> None:
    """The draft into the exercise, as far as the teacher hasn't changed it meanwhile; the rest
    as notes."""
    notes: list[ExerciseNote] = [
        ExerciseNote(about=note.about, text=note.text, fix=_fix(note)) for note in draft.notes
    ]
    rubric: JSONObject = json_of(model=draft.rubric)
    version: RubricVersion | None = exercise.rubric_draft
    if version is not None and _untouched(exercise, version, language):
        version.rubric, version.origin = rubric, "imported"
    else:
        notes.append(
            ExerciseNote(about="rubric", text=KEPT["rubric"][language], fix={"rubric": rubric})
        )
    if draft.sample_solution is not None:  # a suggestion, like every change to the texts
        kept: bool = bool(exercise.sample_solution.strip())
        notes.append(
            ExerciseNote(
                about="solution",
                text=KEPT["solution"][language] if kept else WRITTEN[language],
                fix={"sample_solution": draft.sample_solution, "by_ai": True},
            )
        )
    exercise.notes.extend(notes)
    audit.record(
        session,
        entity=exercise,
        action="drafted_by_ai",
        payload={
            "notes": len(notes),
            "solution_written": draft.sample_solution is not None,
            "rubric_version": version.version if version is not None else None,
        },
    )


def _fix(note: DraftNote) -> JSONObject | None:
    """The note's suggestion in the shape `exercise_notes` applies."""
    if note.solution is not None:
        return {"sample_solution": note.solution}
    if note.rubric is not None:
        return {"rubric": json_of(model=note.rubric)}
    if note.task is not None:
        return {"task": note.task}
    return None


def _untouched(exercise: Exercise, version: RubricVersion, language: Language) -> bool:
    """The empty draft pass 1 started, unchanged: the AI's draft may replace it."""
    return (
        exercise.confirmed_rubric is None
        and version.origin == "structured"
        and version.rubric == json_of(model=new_rubric(language=language))
    )


def _cancelled(session: Session, exercise: Exercise) -> bool:
    """The job was cancelled while the AI worked: its result is dropped, and the exercise
    waits for `redo_drafts`."""
    if exercise.import_id is None:
        return True
    record: ExerciseImport | None = session.get(entity=ExerciseImport, ident=exercise.import_id)
    job: Job | None = None if record is None else draft_job(session, record)
    return job is not None and job.status in {JobStatus.CANCELLING, JobStatus.CANCELLED}
