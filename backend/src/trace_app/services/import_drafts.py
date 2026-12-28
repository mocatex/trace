"""Pass 2 of the AI import of exercises (M8 step 5a.2, spec §4.1): per imported exercise one
AI call (a job item) that drafts its rubric, writes a sample solution where none is given and
checks what is given. The same call drafts the rubric of any exercise on request (step 5d),
optionally from the teacher's marking scheme in plain text: "Draft with AI" for one exercise,
or for every exercise of a form whose rubric is still empty.

Given material is never changed. What the AI finds in it becomes a note on the exercise, with
its fix to apply (services/exercise_notes.py). A written solution is marked "Written by the
AI" until it is changed. Nothing the teacher did meanwhile is overwritten: a rubric or solution
they changed while the AI worked stays, and the AI's version becomes a note.

An exercise whose call fails twice is marked failed and the job goes on; `redo_drafts` tries
the failed ones again (a requested draft is simply requested again).
"""

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.exam import ExamForm, Exercise, ExerciseNote, RubricVersion
from trace_app.db.models.exercise_import import ExerciseImport
from trace_app.db.models.job import Job
from trace_app.domain.exam_settings import Language, as_language
from trace_app.domain.import_drafts import CheckedDraft, Draft, DraftNote, Given, check_draft
from trace_app.domain.jobs import CANCELLABLE, JobStatus
from trace_app.domain.json import JSONObject, json_of
from trace_app.ingestion.exam_material import (
    AI_DPI,
    MaterialPage,
    material_pages,
    page_picture,
    png,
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
from trace_app.llm.import_prompting import (
    DRAFT_PURPOSE,
    TEXT_DRAFT_PURPOSE,
    ExerciseForDraft,
    FigureForDraft,
    draft_request,
)
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exam_import import IMPORT_JOB, material_files
from trace_app.services.exams import check_content_changeable
from trace_app.services.exercises import get_exercise
from trace_app.services.jobs import create_job
from trace_app.services.llm_calls import store_call
from trace_app.storage import figure_files
from trace_app.storage.data_dir import DataDir

IMPORT_DRAFT_JOB: Final[str] = "exercise_import_draft"
REQUESTED_DRAFT_JOB: Final[str] = "exercise_draft"
"""Drafts the teacher asked for: payload {"exercise_ids", "scheme"}."""
SCHEME_MAX_LENGTH: Final[int] = 20_000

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


def settle_drafts(session: Session, exam_id: int) -> bool:
    """Exercises still marked "waiting" whose draft will never come (its job failed, e.g. not
    logged in, or was cancelled) are marked failed, so the AI can be asked again and nothing
    shows "AI drafting" forever. Whether anything changed; the caller commits."""
    waiting: Sequence[Exercise] = session.scalars(
        statement=select(Exercise)
        .join(ExamForm, Exercise.form_id == ExamForm.id)
        .where(ExamForm.exam_id == exam_id, Exercise.ai_draft == "waiting")
    ).all()
    if not waiting:
        return False
    jobs: Sequence[Job] = session.scalars(
        statement=select(Job).where(
            Job.exam_id == exam_id,
            Job.type.in_((IMPORT_JOB, IMPORT_DRAFT_JOB, REQUESTED_DRAFT_JOB)),
            Job.status.in_(CANCELLABLE),
        )
    ).all()
    exercise_ids: set[int] = set()
    import_ids: set[int] = set()
    for job in jobs:
        if job.type == REQUESTED_DRAFT_JOB:
            exercise_ids.update(int(str(i)) for i in _list(job.payload.get("exercise_ids")))
        else:  # pass 1 starts pass 2 when it's done; pass 2 drafts the import's exercises
            import_ids.add(int(str(job.payload.get("import_id"))))
    stuck: list[Exercise] = [
        exercise
        for exercise in waiting
        if exercise.id not in exercise_ids and exercise.import_id not in import_ids
    ]
    for exercise in stuck:
        exercise.ai_draft = "failed"
    if stuck:
        session.flush()
        logger.info("No draft will come for exercises %s: marked failed", [e.id for e in stuck])
    return bool(stuck)


def request_draft(session: Session, exercise_id: int, scheme: str = "") -> Exercise:
    """Draft this exercise's rubric with the AI, from the teacher's marking scheme in plain
    text if one is given (taken as given material: turned into the rubric faithfully, its
    problems noted)."""
    exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
    if exercise is None:
        raise NotFoundError(what="exercise", id=exercise_id)
    check_content_changeable(session, exam=exercise.form.exam)
    settle_drafts(session, exercise.form.exam_id)
    if exercise.ai_draft == "waiting":
        raise ConflictError(code="draft_running", message="The AI is already drafting this rubric")
    _start_requested(session, [exercise], scheme=scheme.strip()[:SCHEME_MAX_LENGTH])
    session.commit()
    return get_exercise(session, exercise_id)


def request_missing_drafts(session: Session, form_id: int) -> int:
    """Draft every exercise of the form whose rubric is still empty (and isn't being drafted);
    returns how many."""
    exercises: Sequence[Exercise] = session.scalars(
        statement=select(Exercise).where(Exercise.form_id == form_id).order_by(Exercise.position)
    ).all()
    if not exercises:
        raise NotFoundError(what="form", id=form_id)
    check_content_changeable(session, exam=exercises[0].form.exam)
    settle_drafts(session, exercises[0].form.exam_id)
    empty: list[Exercise] = [
        exercise
        for exercise in exercises
        if exercise.ai_draft != "waiting" and exercise.rubric_empty
    ]
    if not empty:
        raise ConflictError(
            code="nothing_to_draft", message="Every exercise of this form has a rubric"
        )
    _start_requested(session, empty, scheme="")
    session.commit()
    return len(empty)


def _start_requested(session: Session, exercises: Sequence[Exercise], scheme: str) -> None:
    for exercise in exercises:
        exercise.ai_draft = "waiting"
        audit.record(
            session, entity=exercise, action="draft_requested", payload={"scheme": bool(scheme)}
        )
    create_job(
        session,
        type=REQUESTED_DRAFT_JOB,
        payload={"exercise_ids": [exercise.id for exercise in exercises], "scheme": scheme},
        exam_id=exercises[0].form.exam_id,
    )


def still_waiting(session: Session, exercise_ids: Sequence[int]) -> list[int]:
    """Of these exercises, the ones still waiting for their draft, in their order."""
    return list(
        session.scalars(
            statement=select(Exercise.id)
            .where(Exercise.id.in_(exercise_ids), Exercise.ai_draft == "waiting")
            .order_by(Exercise.position)
        )
    )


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
    sessions: sessionmaker[Session],
    data_dir: DataDir,
    preparer: GraderBackend,
    exercise_id: int,
    job_id: int,
    scheme: str | None = None,
) -> None:
    """Draft one exercise's rubric (and solution) and check it. Nothing is written until the
    AI is done; done once only. `scheme`: the teacher's marking scheme, for a requested draft
    (None: pass 2 of the exercise's import)."""
    request: _Request | None = _gather(sessions, data_dir, exercise_id, scheme)
    if request is None:
        return
    purpose: str = DRAFT_PURPOSE if scheme is None else TEXT_DRAFT_PURPOSE
    draft: Draft | None = _ask(
        sessions,
        preparer,
        request.exam_id,
        build=lambda problems: draft_request(
            request.item,
            request.figures,
            request.pages,
            request.given.language,
            problems,
            purpose=purpose,
        ),
        given=request.given,
    )
    with sessions() as session:
        exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
        if exercise is None or exercise.ai_draft != "waiting" or _cancelled(session, job_id):
            return
        check_content_changeable(session, exam=exercise.form.exam)
        if draft is None:
            logger.warning("No rubric draft for exercise %d", exercise_id)
            exercise.ai_draft = "failed"
        else:
            origin: str = "imported" if scheme is None else "drafted_from_text"
            _put(session, exercise, draft, request.given.language, origin)
            exercise.ai_draft = "done"
        session.commit()


def _gather(
    sessions: sessionmaker[Session], data_dir: DataDir, exercise_id: int, teachers: str | None
) -> _Request | None:
    """`teachers`: the teacher's marking scheme for a requested draft; it replaces one printed
    in the import's material. The import's pages are sent whenever there is one."""
    with sessions() as session:
        exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
        if exercise is None or exercise.ai_draft != "waiting":
            return None
        record: ExerciseImport | None = (
            None
            if exercise.import_id is None
            else session.get(entity=ExerciseImport, ident=exercise.import_id)
        )
        if record is None and teachers is None:
            return None  # pass 2 of an import that was removed meanwhile
        found: JSONObject = (
            {}
            if record is None
            else next(
                (entry for entry in record.found if entry.get("exercise_id") == exercise_id), {}
            )
        )
        numbers: list[int] = [int(str(n)) for n in _list(found.get("pages"))]
        scheme: str = (teachers or str(found.get("rubric_text") or "")).strip()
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
        files = [] if record is None else material_files(data_dir, record)
        given = Given(
            max_points=exercise.max_points,
            point_step=exercise.point_step,
            language=language,
            solution=bool(solution),
            marking_scheme=bool(scheme),
        )
        exam_id: int = exercise.form.exam_id
    found_pages: list[MaterialPage] = material_pages(files)  # none without an import
    pages: list[tuple[int, bytes]] = []
    for number in sorted(set(numbers)):
        if 1 <= number <= len(found_pages):
            page: MaterialPage = found_pages[number - 1]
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


def _put(
    session: Session, exercise: Exercise, draft: Draft, language: Language, origin: str
) -> None:
    """The draft into the exercise, as far as the teacher hasn't changed it meanwhile (or, for
    a requested draft, before); the rest as notes."""
    notes: list[ExerciseNote] = [
        ExerciseNote(about=note.about, text=note.text, fix=_fix(note)) for note in draft.notes
    ]
    rubric: JSONObject = json_of(model=draft.rubric)
    version: RubricVersion | None = exercise.rubric_draft
    if version is not None and exercise.rubric_empty:
        version.rubric, version.origin = rubric, origin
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


def _cancelled(session: Session, job_id: int) -> bool:
    """The job was cancelled while the AI worked: its result is dropped, and the exercise
    waits for `redo_drafts` (or a new request)."""
    job: Job | None = session.get(entity=Job, ident=job_id)
    return job is None or job.status in {JobStatus.CANCELLING, JobStatus.CANCELLED}
