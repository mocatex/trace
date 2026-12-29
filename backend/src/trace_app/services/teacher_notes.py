"""Re-run with context (M10 step 3, spec §4.5): the teacher's note on one answer, and grading
that answer again right away with it. The note stays with the answer and goes into every later
grading of it until removed; changing it makes the answer's grade out of date. Each grade keeps
the note it was made with (AIGrade.teacher_context)."""

from sqlalchemy.orm import Session

from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.job import Job
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.jobs import FINISHED, JobStatus
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_course_active, check_pseudonymized, get_exam
from trace_app.services.grading import OPEN
from trace_app.services.jobs import REGRADE_JOB, create_job, exam_jobs, unfinished_jobs
from trace_app.services.released import check_copies_open
from trace_app.services.student_names import check_no_names

MAX_NOTE: int = 2000


def _sheet(session: Session, sheet_id: int) -> tuple[AnswerSheet, Exam]:
    sheet: AnswerSheet | None = session.get(entity=AnswerSheet, ident=sheet_id)
    if sheet is None:
        raise NotFoundError("answer_sheet", sheet_id)
    return sheet, get_exam(session, sheet.submission.exam_id)


def _check(session: Session, sheet: AnswerSheet, exam: Exam) -> None:
    """409 `class_archived`, `module_archived`, `not_pseudonymized`, `exam_not_graded` (only
    while the exam is graded or reviewed), `answer_blank` (nothing to read), `copies_released`."""
    check_course_active(session, exam)
    check_pseudonymized(exam)
    check_copies_open([sheet.submission])
    if ExamStatus(exam.status) not in OPEN:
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
    text: str | None = (note or "").strip() or None
    if text is not None:
        check_no_names(session, exam, text)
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


def regrading(session: Session, exam_id: int, sheet_id: int, grade: AIGrade | None) -> Job | None:
    """The answer's re-run that hasn't finished; or the last one if it failed and the answer
    has no newer `grade` since (the panel says why)."""
    last: Job | None = next(
        (
            job
            for job in exam_jobs(session, exam_id, REGRADE_JOB)
            if job.payload.get("sheet_id") == sheet_id
        ),
        None,
    )
    if last is None or JobStatus(last.status) not in FINISHED:
        return last
    if last.status != JobStatus.FAILED:
        return None
    return last if grade is None or grade.created_at < last.created_at else None


def regrade(session: Session, sheet_id: int, grader_ready: bool) -> Job:
    """Grades the answer again right away (after any job before it), with its note. 409
    `regrade_running` (it's on its way already), `grader_unavailable` and those of `_check`.
    Commits."""
    sheet, exam = _sheet(session, sheet_id)
    _check(session, sheet, exam)
    running: Job | None = next(
        (
            job
            for job in unfinished_jobs(session, exam.id, REGRADE_JOB)
            if job.payload.get("sheet_id") == sheet_id
        ),
        None,
    )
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
