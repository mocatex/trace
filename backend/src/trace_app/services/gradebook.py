"""The gradebook of a course (spec §4.9): every student's mark in every exam, and the module mark.

An exam's marks are in it once its reports are out: first provisional, as contested exercises can
still change them, then final. A late exam's mark joins with its own release. Nothing is stored:
the marks always come from the exams' results.
"""

from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exam
from trace_app.db.models.scan import Submission
from trace_app.db.models.school_class import Student
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.marks import ModuleMark, module_mark
from trace_app.services import audit
from trace_app.services.courses import get_course
from trace_app.services.exams import check_course_active, get_exam, list_exams_of_course
from trace_app.services.grading_results import answers_by_exercise
from trace_app.services.totals import copy_totals


@dataclass(frozen=True)
class GradebookRow:
    student: Student
    marks: dict[int, Decimal]
    """By exam id; only of the exams whose report the student has."""
    module: ModuleMark | None
    missing: int
    """Exams that count and whose reports are out, without this student's. 0 for a student who
    left: they don't write any more."""


@dataclass(frozen=True)
class Gradebook:
    exams: list[Exam]
    """Oldest first. Without evaluation exams: they measure the AI, not the class."""
    rows: list[GradebookRow]
    """By name; students who left stay in place."""


def gradebook(session: Session, course_id: int) -> Gradebook:
    course = get_course(session, course_id)
    exams: list[Exam] = exams_with_marks(session, course_id)
    out: list[Exam] = [exam for exam in exams if exam.released]
    marks: dict[int, dict[int, Decimal]] = {exam.id: _marks(session, exam) for exam in out}
    students = session.scalars(
        select(Student)
        .where(Student.class_id == course.class_id)
        .order_by(Student.last_name, Student.first_name, Student.id)
    ).all()
    return Gradebook(exams=exams, rows=[_row(student, out, marks) for student in students])


def exams_with_marks(session: Session, course_id: int) -> list[Exam]:
    """The course's exams, oldest first, without evaluation exams."""
    return [
        get_exam(session, exam.id)
        for exam in reversed(list_exams_of_course(session, course_id))
        if not exam.is_evaluation
    ]


def _row(student: Student, out: list[Exam], marks: dict[int, dict[int, Decimal]]) -> GradebookRow:
    own: dict[int, Decimal] = {
        exam.id: mark for exam in out if (mark := marks[exam.id].get(student.id)) is not None
    }
    return row_of(student, out, own)


def row_of(student: Student, out: list[Exam], own: dict[int, Decimal]) -> GradebookRow:
    """`out`: the course's exams whose reports are out; `own`: the student's marks in them."""
    return GradebookRow(
        student=student,
        marks=own,
        module=module_mark([(own[exam.id], exam.weight) for exam in out if exam.id in own]),
        missing=sum(exam.weight > 0 and exam.id not in own for exam in out)
        if student.left_at is None
        else 0,
    )


def _marks(session: Session, exam: Exam) -> dict[int, Decimal]:
    """By student id, of the copies whose report is out."""
    whose: dict[int, int] = {
        copy.id: copy.student_id
        for copy in session.scalars(select(Submission).where(Submission.exam_id == exam.id))
        if copy.released and copy.student_id is not None
    }
    return {
        whose[total.copy_id]: total.mark
        for total in copy_totals(exam, answers_by_exercise(session, exam))
        if total.copy_id in whose and total.mark is not None
    }


def is_final(exam: Exam) -> bool:
    return ExamStatus(exam.status) == ExamStatus.FINAL


def set_weight(session: Session, exam_id: int, weight: Decimal) -> Exam:
    """In every status: finished results don't change by it. 409 `class_archived`,
    `module_archived`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    check_course_active(session, exam)
    if weight != exam.weight:
        audit.record(
            session,
            entity=exam,
            action="weight_changed",
            payload={"from": float(exam.weight), "to": float(weight)},
        )
        exam.weight = weight
        session.commit()
    return exam
