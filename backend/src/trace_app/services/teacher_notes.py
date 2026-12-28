"""Re-run with context (M10 step 3, spec §4.5): the teacher's note on one answer, and grading
that answer again right away with it. The note stays with the answer and goes into every later
grading of it until removed; changing it makes the answer's grade out of date. Each grade keeps
the note it was made with (AIGrade.teacher_context)."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam
from trace_app.db.models.job import Job
from trace_app.db.models.school_class import Student
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.jobs import FINISHED, JobStatus
from trace_app.domain.teacher_notes import names_in
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_course_active, check_pseudonymized, get_exam
from trace_app.services.jobs import cancel_job, create_job

REGRADE_JOB: str = "regrade"
"""Grades one answer again: payload {"sheet_id"}."""

MAX_NOTE: int = 2000

_OPEN: tuple[ExamStatus, ...] = (ExamStatus.GRADING, ExamStatus.REVIEW)


def _sheet(session: Session, sheet_id: int) -> tuple[AnswerSheet, Exam]:
    sheet: AnswerSheet | None = session.get(entity=AnswerSheet, ident=sheet_id)
    if sheet is None:
        raise NotFoundError("answer_sheet", sheet_id)
    return sheet, get_exam(session, sheet.submission.exam_id)


def _check(session: Session, sheet: AnswerSheet, exam: Exam) -> None:
    """409 `class_archived`, `module_archived`, `not_pseudonymized`, `exam_not_graded` (only
    while the exam is graded or reviewed), `answer_blank` (nothing to read)."""
    check_course_active(session, exam)
    check_pseudonymized(exam)
    if ExamStatus(exam.status) not in _OPEN:
        raise ConflictError(
            code="exam_not_graded",
            message=f"Exam {exam.exam_code} is in {exam.status}: its answers can't be graded again",
            ids=[exam.id],
        )
    if sheet.is_blank:
        raise ConflictError(
            code="answer_blank", message="A blank answer isn't sent to the AI", ids=[sheet.id]
        )


def save_note(session: Session, sheet_id: int, note: str | None) -> AnswerSheet:
    """Sets (or with an empty note removes) the answer's note. 409 `note_names_student` if it
    contains a name of the class (it goes to the AI), and those of `_check`. Commits."""
    sheet, exam = _sheet(session, sheet_id)
    _check(session, sheet, exam)
    text: str | None = (note or "").strip()[:MAX_NOTE] or None
    if text is not None:
        students: Sequence[Student] = session.scalars(
            select(Student).where(Student.class_id == exam.course.class_id)
        ).all()
        if names_in(text, [(s.last_name, s.first_name) for s in students]):
            raise ConflictError(
                code="note_names_student",
                message="The note contains a student's name: it goes to the AI, so leave it out",
                ids=[sheet.id],
            )
    if text != sheet.teacher_note:
        sheet.teacher_note = text
        audit.record(
            session,
            entity=sheet,
            action="note_changed" if text is not None else "note_removed",
            payload={"note": text},
        )
    session.commit()
    return sheet


def regrading(session: Session, sheet_id: int) -> Job | None:
    """The answer's re-run that hasn't finished, if any."""
    jobs: Sequence[Job] = session.scalars(
        select(Job).where(Job.type == REGRADE_JOB).order_by(Job.id.desc())
    ).all()
    return next(
        (
            job
            for job in jobs
            if job.payload.get("sheet_id") == sheet_id and JobStatus(job.status) not in FINISHED
        ),
        None,
    )


def regrade(session: Session, sheet_id: int, grader_ready: bool) -> Job:
    """Grades the answer again right away (after any job before it), with its note. 409
    `regrade_running` (it's on its way already), `grader_unavailable` and those of `_check`.
    Commits."""
    sheet, exam = _sheet(session, sheet_id)
    _check(session, sheet, exam)
    running: Job | None = regrading(session, sheet_id)
    if running is not None:
        raise ConflictError(
            code="regrade_running",
            message="This answer is being graded again already",
            ids=[running.id],
        )
    if not grader_ready:
        raise ConflictError(
            code="grader_unavailable",
            message="The grader set for TRACE isn't available yet",
            ids=[exam.id],
        )
    job: Job = create_job(
        session, type=REGRADE_JOB, payload={"sheet_id": sheet.id}, exam_id=exam.id
    )
    session.commit()
    return job


def stop_regrades(session: Session, exam_id: int) -> None:
    """Cancels the exam's unfinished re-runs (going back to the scans)."""
    for job in session.scalars(
        select(Job).where(Job.exam_id == exam_id, Job.type == REGRADE_JOB)
    ).all():
        if JobStatus(job.status) not in FINISHED:
            cancel_job(session, job.id)
