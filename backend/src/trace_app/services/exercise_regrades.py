"""Grading an exercise again from the review, with the teacher's comment (spec §4.6, M11 step 3c):
what they do about an observation of the AI, e.g. "I didn't say it had to be a for loop".

For everyone, the comment extends the rubric (domain/rubric.py, `clarification`) as a new confirmed
version, so it counts for every later grading too. For some answers only, it becomes the
teacher's note on each of them (services/teacher_notes.py): the rubric, and with it everyone
else's grades, stays as it is. Either way a job (jobs/regrade_exercise.py) then grades the
answers whose grade is out of date, and compares the class again.
"""

from collections.abc import Sequence

from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam, Exercise, RubricVersion
from trace_app.db.models.job import Job
from trace_app.domain.jobs import FINISHED, JobStatus
from trace_app.services import audit
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_pseudonymized, get_exam
from trace_app.services.grading import to_grade
from trace_app.services.jobs import REGRADE_EXERCISE_JOB, create_job, exam_jobs
from trace_app.services.released import check_copies_open, check_form_open
from trace_app.services.review import check_in_review
from trace_app.services.student_names import check_no_names
from trace_app.services.teacher_notes import MAX_NOTE


def regrade(
    session: Session,
    exercise_id: int,
    comment: str,
    sheet_ids: Sequence[int] | None,
    grader_ready: bool,
) -> Job:
    """Grades the exercise again with the comment: every answer, or only `sheet_ids`. For
    everyone, `comment` is the rubric's whole clarification (it replaces an earlier one); for
    some answers it's added to the note they have.

    409 `exercise_regrade_running`, `note_names_student` (it goes to the AI), `comment_unchanged`
    (the rubric says so already), `answer_blank`, `note_too_long`, `grader_unavailable`,
    `not_pseudonymized`, `form_released`, `copies_released` and those of `check_in_review`.
    Commits."""
    exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
    if exercise is None:
        raise NotFoundError("exercise", exercise_id)
    exam: Exam = get_exam(session, exercise.form.exam_id)
    check_in_review(session, exam)
    check_pseudonymized(exam)
    check_no_names(session, exam, comment)
    running: Job | None = latest_jobs(session, exam.id).get(exercise_id)
    if running is not None and JobStatus(running.status) not in FINISHED:
        raise ConflictError(
            code="exercise_regrade_running",
            message=f"Exercise {exercise.label} is being graded again already",
            ids=[running.id],
        )
    if not grader_ready:
        raise ConflictError(
            code="grader_unavailable",
            message="The grader set for TRACE isn't available yet",
            ids=[exam.id],
        )
    if sheet_ids is None:
        check_form_open(exercise.form)  # the rubric is everyone's
        _clarify(session, exercise, comment)
    else:
        _add_note(session, exercise, sheet_ids, comment)
    session.flush()
    session.expire_all()  # the exercise's rubric versions and the notes, as they are now
    open_sheets: set[int] = set(to_grade(session, exam))
    job: Job = create_job(
        session,
        type=REGRADE_EXERCISE_JOB,
        payload={
            "exercise_id": exercise_id,
            "sheet_ids": [
                a.sheet.id
                for a in answers_of_exam(session, exam)
                if a.sheet.exercise_id == exercise_id and a.sheet.id in open_sheets
            ],
        },
        exam_id=exam.id,
    )
    session.commit()
    return job


def latest_jobs(session: Session, exam_id: int) -> dict[int, Job]:
    """Each exercise's newest job of this kind, finished or not, by exercise id."""
    found: dict[int, Job] = {}
    for job in exam_jobs(session, exam_id, REGRADE_EXERCISE_JOB):  # newest first
        exercise_id = job.payload.get("exercise_id")
        if isinstance(exercise_id, int):
            found.setdefault(exercise_id, job)
    return found


def _clarify(session: Session, exercise: Exercise, text: str) -> None:
    """The confirmed rubric with this clarification, as the next version, confirmed at once: its
    criteria and points stay, so there's nothing to check again."""
    confirmed: RubricVersion | None = exercise.confirmed_rubric
    assert confirmed is not None  # a graded exercise has one, and it's never deleted
    if text == confirmed.rubric.get("clarification", ""):
        raise ConflictError(
            code="comment_unchanged",
            message="The rubric has this comment already",
            ids=[exercise.id],
        )
    version = RubricVersion(
        version=max(v.version for v in exercise.rubric_versions) + 1,
        rubric={**confirmed.rubric, "clarification": text},
        origin=confirmed.origin,
        confirmed_at=utc_now(),
    )
    exercise.rubric_versions.append(version)
    audit.record(
        session,
        entity=version,
        action="clarified",
        payload={"version": version.version, "clarification": text},
    )


def _add_note(session: Session, exercise: Exercise, sheet_ids: Sequence[int], text: str) -> None:
    sheets: list[AnswerSheet] = []
    for sheet_id in dict.fromkeys(sheet_ids):
        sheet: AnswerSheet | None = session.get(entity=AnswerSheet, ident=sheet_id)
        if sheet is None or sheet.exercise_id != exercise.id:
            raise NotFoundError("answer_sheet", sheet_id)
        sheets.append(sheet)
    check_copies_open(sheet.submission for sheet in sheets)
    if blank := [sheet.id for sheet in sheets if sheet.is_blank]:
        raise ConflictError(
            code="answer_blank", message="A blank answer isn't sent to the AI", ids=blank
        )
    notes: dict[int, str] = {
        sheet.id: f"{sheet.teacher_note}\n{text}" if sheet.teacher_note is not None else text
        for sheet in sheets
    }
    if too_long := [id for id, note in notes.items() if len(note) > MAX_NOTE]:
        raise ConflictError(
            code="note_too_long",
            message=f"With the note these answers have already, it's over {MAX_NOTE} characters",
            ids=too_long,
        )
    for sheet in sheets:
        sheet.teacher_note = notes[sheet.id]
        audit.record(
            session, entity=sheet, action="note_changed", payload={"note": sheet.teacher_note}
        )
