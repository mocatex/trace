"""The teacher's review of an exam (spec §4.6). So far: which answers are in the review set."""

from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exam
from trace_app.domain.exam_settings import ExamSettings
from trace_app.domain.review import AnswerToReview, ReviewReason, review_set
from trace_app.services import cohort
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.exams import get_exam
from trace_app.services.grading import latest_grades


def review_set_of(session: Session, exam_id: int) -> dict[int, ReviewReason]:
    """The answers of the exam the teacher must check (by sheet id, by copy and exercise), and
    why.

    An answer whose grade is out of date keeps its place by that grade until it's graded again,
    so the sample doesn't move meanwhile; one never graded isn't in it yet. Consistency
    warnings count while their cohort pass is current."""
    exam: Exam = get_exam(session, exam_id)
    answers = answers_of_exam(session, exam)
    latest = latest_grades(session, [a.sheet.id for a in answers])
    warned: set[str] = {
        pseudonym
        for found in cohort.states(session, exam).values()
        for pseudonym in cohort.current_warnings(found)
    }
    return review_set(
        [
            AnswerToReview(
                sheet_id=answer.sheet.id,
                exercise_id=answer.sheet.exercise_id,
                flagged=bool(grade.flags) or grade.outcome != "graded",
                warned=answer.sheet.pseudonym in warned,
            )
            for answer in answers
            if (grade := latest.get(answer.sheet.id)) is not None
        ],
        sample_percent=ExamSettings.model_validate(obj=exam.settings).review_sample_percent,
        seed=exam.review_seed,
    )
