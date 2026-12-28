"""Names never go to the AI: the check of every text the teacher writes that goes there with an
answer (a note on it, a calibration example's comment)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exam
from trace_app.db.models.school_class import Student
from trace_app.domain.teacher_notes import names_in
from trace_app.services.errors import ConflictError


def check_no_names(session: Session, exam: Exam, text: str) -> None:
    """409 `note_names_student` if the text contains a name of the exam's class."""
    students = session.scalars(
        select(Student).where(Student.class_id == exam.course.class_id)
    ).all()
    if names_in(text, [(s.last_name, s.first_name) for s in students]):
        raise ConflictError(
            code="note_names_student",
            message="The text contains a student's name: it goes to the AI, so leave it out",
            ids=[exam.id],
        )
