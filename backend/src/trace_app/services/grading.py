"""Grading, pass 1 (spec §4.5): every answer gets a result, one AI call each.

A result is an AI grade (db/models/grading.py): the AI's points, 0 points for a blank answer
(no call), or no points and a flag when the AI gave no usable result twice, or part of the
answer's picture is missing (graded by hand in the review). A grade is current while its
rubric version is the exercise's confirmed one and the answer is what was graded
(`input_version`: its pictures, whether it's blank); else it's stale, and the next run grades
the answer again.

A run is a job (jobs/grade_answers.py), one answer per item, a few at a time. Each item
checks the pseudonymization first, cuts the answer's pictures and sends them named only by
the pseudonym, checks the result against the rubric (domain/grading.py) and asks once more
with the problems. Every call is stored as soon as it returns, usable or not. When every
answer has a current result (and every cohort pass is done, services/cohort.py), the exam moves
on to the review.
"""

import hashlib
import io
import json
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Final

from PIL import Image
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.base import utc_now
from trace_app.db.engine import end_transaction
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.calibration import CalibrationExample
from trace_app.db.models.exam import Exam, Exercise, RubricVersion
from trace_app.db.models.grading import AIGrade, LLMCall
from trace_app.db.models.job import Job
from trace_app.domain.exam_settings import ExamSettings, as_language
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.grading import Checked, GradeOutput, check_grade, problems_note
from trace_app.domain.jobs import FINISHED, JobStatus
from trace_app.domain.json import JSONObject
from trace_app.domain.rubric import Rubric
from trace_app.jobs.handler import UsageLimitReachedError
from trace_app.llm.backend import (
    GraderBackend,
    GradeReply,
    GradeRequest,
    GraderError,
    GraderUnavailableError,
    UsageLimitError,
)
from trace_app.llm.prompting import (
    AnswerForGrading,
    ExampleForGrading,
    ExerciseForGrading,
    Figure,
    grade_request,
)
from trace_app.services import blanks, calibration, teacher_notes
from trace_app.services.answer_sheets import Answer, answer_of, answers_of_exam, cut_part
from trace_app.services.errors import ConflictError
from trace_app.services.exams import check_course_active, check_pseudonymized, get_exam
from trace_app.services.jobs import cancel_job, create_job
from trace_app.storage.data_dir import DataDir

logger: logging.Logger = logging.getLogger(name=__name__)

GRADE_JOB: Final[str] = "grade"


# ---- Which answers need a result ---------------------------------------------------------


def input_version(answer: Answer) -> str:
    """What a grade of the answer is about: its pictures (or typed text), whether it's blank,
    the exercise's calibration examples and the teacher's note (if any). A grade made on another
    version is stale."""
    sheet: AnswerSheet = answer.sheet
    inputs: list[object] = [
        [part.version for part in answer.parts],
        sheet.content_type,
        sheet.text,
        sheet.is_blank,
    ]
    examples: str | None = calibration.exercise_fingerprint(sheet.exercise)
    if examples is not None:  # without: the same version as before examples existed
        inputs.append(examples)
    if sheet.teacher_note is not None:  # without: the same version as before notes existed
        inputs.append(["note", sheet.teacher_note])
    return hashlib.sha256(json.dumps(inputs).encode()).hexdigest()[:12]


def latest_grades(session: Session, sheet_ids: Sequence[int]) -> dict[int, AIGrade]:
    """Each answer's latest grade (current or stale)."""
    latest: dict[int, AIGrade] = {}
    for grade in session.scalars(
        select(AIGrade).where(AIGrade.answer_sheet_id.in_(sheet_ids)).order_by(AIGrade.id)
    ):
        latest[grade.answer_sheet_id] = grade
    return latest


def confirmed_rubrics(exam: Exam) -> dict[int, int | None]:
    """Each exercise's confirmed rubric version: what grading uses."""
    return {
        exercise.id: rubric.id if (rubric := exercise.confirmed_rubric) is not None else None
        for form in exam.forms
        for exercise in form.exercises
    }


def is_current(grade: AIGrade | None, answer: Answer, rubric_ids: dict[int, int | None]) -> bool:
    return (
        grade is not None
        and grade.rubric_version_id == rubric_ids.get(answer.sheet.exercise_id)
        and grade.input_version == input_version(answer)
    )


def to_grade(session: Session, exam: Exam) -> list[int]:
    """The answer sheets without a current result, by copy and exercise."""
    answers: list[Answer] = answers_of_exam(session, exam)
    latest: dict[int, AIGrade] = latest_grades(session, [a.sheet.id for a in answers])
    rubric_ids: dict[int, int | None] = confirmed_rubrics(exam)
    return [a.sheet.id for a in answers if not is_current(latest.get(a.sheet.id), a, rubric_ids)]


# ---- Progress -------------------------------------------------------------------------------


@dataclass(frozen=True)
class GradingProgress:
    answers: int
    graded: int
    """By the AI (current results)."""
    blank: int
    by_hand: int
    """No usable result: the teacher grades them in the review."""
    flagged: int
    """Graded by the AI, with a flag."""
    stale: int
    """Graded on another rubric version or another picture: graded again by the next run."""
    open: int
    """Not graded yet."""
    job: Job | None
    """The latest run."""


def progress(session: Session, exam_id: int) -> GradingProgress:
    exam: Exam = get_exam(session, exam_id)
    answers: list[Answer] = answers_of_exam(session, exam)
    latest: dict[int, AIGrade] = latest_grades(session, [a.sheet.id for a in answers])
    rubric_ids: dict[int, int | None] = confirmed_rubrics(exam)
    current: list[AIGrade] = []
    stale: int = 0
    for answer in answers:
        grade: AIGrade | None = latest.get(answer.sheet.id)
        if grade is not None and is_current(grade, answer, rubric_ids):
            current.append(grade)
        elif grade is not None:
            stale += 1
    graded: list[AIGrade] = [g for g in current if g.outcome == "graded"]
    return GradingProgress(
        answers=len(answers),
        graded=len(graded),
        blank=sum(g.outcome == "blank" for g in current),
        by_hand=sum(g.outcome == "failed" for g in current),
        flagged=sum(bool(g.flags) for g in graded),
        stale=stale,
        open=len(answers) - len(current) - stale,
        job=_latest_run(session, exam.id),
    )


def _runs(session: Session, exam_id: int) -> Sequence[Job]:
    return session.scalars(
        select(Job).where(Job.exam_id == exam_id, Job.type == GRADE_JOB).order_by(Job.id.desc())
    ).all()


def _latest_run(session: Session, exam_id: int) -> Job | None:
    runs: Sequence[Job] = _runs(session, exam_id)
    return runs[0] if runs else None


RECENT: Final[timedelta] = timedelta(days=7)
"""How long a run that has ended stays in the sidebar's list."""


def recent_runs(session: Session) -> list[tuple[Job, Exam]]:
    """The grading runs for the sidebar, newest first: every unfinished one, and those done or
    failed in the last 7 days (whether the teacher has looked is kept in the browser). A
    cancelled run was stopped by the teacher, so it isn't listed."""
    ended: list[str] = [JobStatus.DONE.value, JobStatus.FAILED.value]
    rows = session.execute(
        select(Job, Exam)
        .join(Exam, Exam.id == Job.exam_id)
        .where(
            Job.type == GRADE_JOB,
            or_(
                Job.status.not_in([s.value for s in FINISHED]),
                and_(Job.status.in_(ended), Job.finished_at >= utc_now() - RECENT),
            ),
        )
        .order_by(Job.id.desc())
    ).all()
    return [(job, exam) for job, exam in rows]


# ---- Starting and stopping a run -------------------------------------------------------------


def start(
    session: Session,
    exam_id: int,
    grader_ready: bool,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> Job:
    """A run that grades every answer without a current result, now or at `start_at`. 409
    `not_pseudonymized`, `exam_not_grading` (only while the exam is being graded),
    `grading_running` (a run is on its way), `grader_unavailable`, `job_end_before_start`,
    `class_archived`, `module_archived`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    check_course_active(session, exam)
    check_pseudonymized(exam)
    if exam.status != ExamStatus.GRADING:
        raise ConflictError(
            code="exam_not_grading",
            message=f"Exam {exam.exam_code} is in {exam.status}: it can't be graded now",
            ids=[exam.id],
        )
    unfinished: list[int] = [
        run.id for run in _runs(session, exam.id) if JobStatus(run.status) not in FINISHED
    ]
    if unfinished:
        raise ConflictError(
            code="grading_running",
            message="A grading run of this exam is on its way already",
            ids=unfinished,
        )
    not_ready: list[int] = calibration.not_ready(session, exam)
    if not_ready:
        raise ConflictError(
            code="calibration_not_ready",
            message="Grade the calibration examples of every exercise first",
            ids=not_ready,
        )
    if not grader_ready:
        raise ConflictError(
            code="grader_unavailable",
            message="The grader set for TRACE isn't available yet",
            ids=[exam.id],
        )
    job: Job = create_job(
        session, type=GRADE_JOB, payload={}, exam_id=exam.id, start_at=start_at, end_at=end_at
    )
    session.commit()
    return job


def stop_runs(session: Session, exam_id: int) -> None:
    """Cancels the exam's unfinished runs (going back to the scans): calls already sent
    finish and are stored, no new one starts."""
    for run in _runs(session, exam_id):
        if JobStatus(run.status) not in FINISHED:
            cancel_job(session, run.id)
    teacher_notes.stop_regrades(session, exam_id)


# ---- Grading one answer ----------------------------------------------------------------------


@dataclass(frozen=True)
class _Result:
    outcome: str
    """"graded", "blank" or "failed"."""
    points: Decimal | None = None
    llm_call_id: int | None = None
    transcription: str = ""
    breakdown: tuple[JSONObject, ...] = ()
    """In the rubric's order."""
    feedback: str = ""
    flags: tuple[JSONObject, ...] = ()


@dataclass(frozen=True)
class _Graded:
    """An answer's result, and what it's about."""

    rubric_version_id: int
    version: str
    result: _Result
    note: str | None = None
    """The teacher's note the call got: kept with the grade."""


@dataclass(frozen=True)
class _Task:
    """Everything one answer's call needs, gathered before it (a call can take a minute: no
    database session stays open meanwhile)."""

    exam_id: int
    exercise_id: int
    rubric_version_id: int
    version: str
    rubric: Rubric
    exercise: ExerciseForGrading
    answer: AnswerForGrading


def grade_answer(
    sessions: sessionmaker[Session],
    data_dir: DataDir,
    grader: GraderBackend,
    sheet_id: int,
    *,
    again: bool = False,
) -> None:
    """Grades one answer, unless it has a current result already (or is gone); `again`: also
    then (the teacher asked to grade it again). 409
    `not_pseudonymized` if the exam isn't confirmed (the run fails). UsageLimitReachedError:
    the run pauses, the answer stays open. GraderUnavailableError: the run fails."""
    with sessions() as session:
        prepared: _Task | _Graded | None = _prepare(session, data_dir, sheet_id, again=again)
        if isinstance(prepared, _Graded):  # blank, or a picture missing: no call
            _store_grade(session, sheet_id, prepared)
        if not isinstance(prepared, _Task):
            return
    result: _Result = _ask(sessions, grader, prepared)
    with sessions() as session:
        _store_grade(
            session,
            sheet_id,
            _Graded(prepared.rubric_version_id, prepared.version, result, prepared.answer.note),
        )


def _prepare(
    session: Session, data_dir: DataDir, sheet_id: int, *, again: bool = False
) -> _Task | _Graded | None:
    """The call to make; or the result without one (blank, a picture missing); or None if
    there's nothing to do (a current result, unless `again`)."""
    sheet: AnswerSheet | None = session.get(entity=AnswerSheet, ident=sheet_id)
    if sheet is None:
        return None  # its copy was changed meanwhile
    exam: Exam = get_exam(session, sheet.submission.exam_id)
    check_pseudonymized(exam)
    blanks.measure(session, data_dir, [answer_of(session, sheet_id)])
    answer: Answer = answer_of(session, sheet_id)
    exercise: Exercise = answer.sheet.exercise
    rubric_version: RubricVersion | None = exercise.confirmed_rubric
    if rubric_version is None or not answer.parts:
        raise ConflictError(
            code="not_ready",
            message=f"Exercise {exercise.label} has no confirmed rubric or no region",
            ids=[exercise.id],
        )
    if not again and is_current(
        latest_grades(session, [sheet_id]).get(sheet_id), answer, {exercise.id: rubric_version.id}
    ):
        return None
    rubric: Rubric = Rubric.model_validate(obj=rubric_version.rubric)
    version: str = input_version(answer)
    if answer.sheet.is_blank:
        return _Graded(
            rubric_version.id,
            version,
            _Result(
                outcome="blank",
                points=Decimal(0),
                breakdown=tuple(
                    {"criterion_id": c.id, "points": 0.0, "comment": ""} for c in rubric.criteria
                ),
                flags=(_flag("blank"),),
            ),
        )
    examples: list[tuple[Answer, CalibrationExample]] = [
        (answer_of(session, example.answer_sheet_id), example)
        for example in exercise.calibration_examples
        if calibration.is_on(exam)
        and calibration.is_graded(example, exercise)
        and example.answer_sheet_id != sheet_id  # an example is graded without itself
    ]
    end_transaction(session)  # cutting takes a moment: others may write meanwhile
    pictures: list[Image.Image | None] = [cut_part(data_dir, part) for part in answer.parts]
    missing: list[int] = sorted(
        {
            part.area.page
            for part, picture in zip(answer.parts, pictures, strict=True)
            if picture is None
        }
    )
    if missing:
        pages: str = ", ".join(str(page) for page in missing)
        return _Graded(
            rubric_version.id,
            version,
            _Result(
                outcome="failed",
                flags=(
                    _flag("partial", reason=f"Page {pages} of this copy is missing", hint=pages),
                ),
            ),
        )
    return _Task(
        exam_id=exam.id,
        exercise_id=exercise.id,
        rubric_version_id=rubric_version.id,
        version=version,
        rubric=rubric,
        exercise=replace(
            exercise_for_grading(data_dir, exam, exercise, rubric),
            examples=tuple(_example(data_dir, *pair) for pair in examples),
        ),
        answer=AnswerForGrading(
            pseudonym=sheet.pseudonym,
            pictures=[_png(picture) for picture in pictures if picture is not None],
            note=sheet.teacher_note,
        ),
    )


def exercise_for_grading(
    data_dir: DataDir, exam: Exam, exercise: Exercise, rubric: Rubric
) -> ExerciseForGrading:
    """What the AI gets to know about the exercise, with its figures (read from the data
    folder): the same for every answer, and for the cohort pass."""
    settings: ExamSettings = ExamSettings.model_validate(obj=exam.settings)
    return ExerciseForGrading(
        label=exercise.label,
        title=exercise.title,
        task=exercise.task,
        sample_solution=exercise.sample_solution,
        max_points=exercise.max_points,
        point_step=exercise.point_step,
        rubric=rubric,
        figures={
            figure.name: Figure(
                media_type=figure.media_type,
                data=data_dir.figure_file(figure.sha256, figure.extension).read_bytes(),
            )
            for figure in exercise.figures
        },
        language=as_language(exam.language),
        address=settings.address,
    )


def _example(data_dir: DataDir, answer: Answer, example: CalibrationExample) -> ExampleForGrading:
    """A calibration example as the grading calls get it: its pictures (cut like the answers)
    and the teacher's points."""
    cut: list[Image.Image | None] = [cut_part(data_dir, part) for part in answer.parts]
    return ExampleForGrading(
        pictures=tuple(_png(picture) for picture in cut if picture is not None),
        points=tuple(
            (str(item["criterion_id"]), Decimal(str(item["points"]))) for item in example.breakdown
        ),
        comment=example.comment,
    )


def _png(picture: Image.Image) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue()


def _flag(kind: str, reason: str = "", hint: str = "") -> JSONObject:
    return {"type": kind, "reason": reason, "region_hint": hint}


def _ask(sessions: sessionmaker[Session], grader: GraderBackend, task: _Task) -> _Result:
    """The AI's result, checked; once more if the first try fails (with its problems, if it
    had a result). Every call is stored as it returns."""
    request: GradeRequest = grade_request(task.exercise, task.answer)
    last_call: int | None = None
    trouble: str = ""
    for attempt in (1, 2):
        started: float = time.monotonic()
        try:
            reply: GradeReply = grader.grade(request)
        except UsageLimitError as error:
            raise UsageLimitReachedError(resume_after=error.resume_after) from error
        except GraderUnavailableError:
            raise
        except GraderError as error:
            trouble = str(error) or type(error).__name__
            last_call = _store_call(
                sessions, grader, task, request, started, error=trouble, raw=error.raw
            )
            request = replace(request, attempt=attempt + 1)
            continue
        checked: Checked = check_grade(
            reply.output, task.rubric, task.exercise.point_step, task.answer.pseudonym
        )
        trouble = problems_note(checked.problems)
        last_call = _store_call(
            sessions, grader, task, request, started, reply=reply, problems=trouble or None
        )
        if checked.output is not None:
            return _graded(checked.output, task.rubric, last_call)
        request = grade_request(task.exercise, task.answer, checked.problems)
    return _Result(
        outcome="failed", llm_call_id=last_call, flags=(_flag("invalid_output", reason=trouble),)
    )


def _graded(output: GradeOutput, rubric: Rubric, call_id: int) -> _Result:
    order: dict[str, int] = {criterion.id: i for i, criterion in enumerate(rubric.criteria)}
    return _Result(
        outcome="graded",
        points=output.points,
        llm_call_id=call_id,
        transcription=output.transcription,
        breakdown=tuple(
            {
                "criterion_id": item.criterion_id,
                "points": float(item.points),
                "comment": item.comment,
            }
            for item in sorted(output.breakdown, key=lambda item: order[item.criterion_id])
        ),
        feedback=output.feedback,
        flags=tuple(flag.model_dump() for flag in output.flags),
    )


def _store_call(
    sessions: sessionmaker[Session],
    grader: GraderBackend,
    task: _Task,
    request: GradeRequest,
    started: float,
    reply: GradeReply | None = None,
    problems: str | None = None,
    error: str | None = None,
    raw: str | None = None,
) -> int:
    """Stored at once, in its own transaction: a call made is never lost. A failed call keeps
    what the backend answered (`raw`), if anything."""
    call = LLMCall(
        exam_id=task.exam_id,
        exercise_id=task.exercise_id,
        rubric_version_id=task.rubric_version_id,
        purpose="grade",
        backend=grader.name,
        model=reply.model if reply is not None else None,
        prompt_version=request.prompt_version,
        attempt=request.attempt,
        pseudonyms=[request.pseudonym],
        request=request.record(),
        response_raw=reply.raw if reply is not None else raw,
        usage=reply.usage.record() if reply is not None else None,
        status="error" if reply is None else ("invalid" if problems is not None else "ok"),
        error=error or problems,
        duration_ms=round((time.monotonic() - started) * 1000),
    )
    with sessions() as session:
        session.add(instance=call)
        session.commit()
        return call.id


def _store_grade(session: Session, sheet_id: int, graded: _Graded) -> None:
    """The answer's new result; dropped if its copy was changed meanwhile."""
    result: _Result = graded.result
    session.add(
        instance=AIGrade(
            answer_sheet_id=sheet_id,
            llm_call_id=result.llm_call_id,
            rubric_version_id=graded.rubric_version_id,
            input_version=graded.version,
            outcome=result.outcome,
            points=result.points,
            transcription=result.transcription,
            breakdown=list(result.breakdown),
            feedback=result.feedback,
            flags=list(result.flags),
            teacher_context=graded.note,
        )
    )
    try:
        session.commit()
    except IntegrityError:  # the answer sheet went with its copy meanwhile
        session.rollback()
        logger.info("Answer sheet %d is gone: its grade isn't stored", sheet_id)
