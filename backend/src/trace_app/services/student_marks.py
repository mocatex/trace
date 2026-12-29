"""One student's marks in every course of their class (spec §4.9, the student panel), with their
reports and what they contested.

Which exercises are contested stays hidden until they are compared with the old points: before
that the teacher grades them again without knowing whose they are.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.course import Course
from trace_app.db.models.exam import Exam
from trace_app.db.models.scan import Submission
from trace_app.db.models.school_class import Student
from trace_app.services import veto_regrades
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.courses import list_courses_of_class
from trace_app.services.gradebook import GradebookRow, exams_with_marks, row_of
from trace_app.services.grading_results import AnswerResult, answer_results
from trace_app.services.students import get_student
from trace_app.services.totals import CopyTotal, copy_totals
from trace_app.services.veto_items import items_of
from trace_app.services.veto_regrades import Contested


@dataclass(frozen=True)
class StudentExam:
    exam: Exam
    total: CopyTotal | None = None
    """None: the student has no report of it."""
    final_report: bool = False
    contested: list[Contested] = field(default_factory=list)
    """Already compared, in the exam's order."""
    contested_open: int = 0
    """Contested exercises not compared yet."""


@dataclass(frozen=True)
class StudentCourse:
    course: Course
    exams: list[StudentExam]
    """Oldest first."""
    row: GradebookRow
    """As in the course's gradebook."""


@dataclass(frozen=True)
class StudentMarks:
    student: Student
    courses: list[StudentCourse]
    """Newest term first; only courses with exams."""


def student_marks(session: Session, student_id: int) -> StudentMarks:
    student: Student = get_student(session, student_id)
    courses: list[StudentCourse] = []
    for course in list_courses_of_class(session, student.class_id):
        exams: list[Exam] = exams_with_marks(session, course.id)
        if not exams:
            continue
        found: list[StudentExam] = [_exam(session, exam, student) for exam in exams]
        own = {
            e.exam.id: e.total.mark
            for e in found
            if e.total is not None and e.total.mark is not None
        }
        out: list[Exam] = [exam for exam in exams if exam.released]
        courses.append(StudentCourse(course, found, row_of(student, out, own)))
    return StudentMarks(student, courses)


def _exam(session: Session, exam: Exam, student: Student) -> StudentExam:
    copies: Sequence[Submission] = session.scalars(
        select(Submission).where(Submission.exam_id == exam.id, Submission.student_id == student.id)
    ).all()
    copy: Submission | None = next((c for c in copies if c.released), None)
    if copy is None:
        return StudentExam(exam)
    contested: list[Contested] = []
    waiting: int = 0
    if any(item.submission_id == copy.id for item in items_of(session, exam.id)):
        items: list[Contested] = [
            c
            for c in veto_regrades.overview(session, exam.id).items
            if c.item.submission_id == copy.id
        ]
        contested = [c for c in items if c.state == "compared"]
        waiting = len(items) - len(contested)
    return StudentExam(
        exam=exam,
        total=_total(session, exam, copy),
        final_report=any(report.kind == "final" for report in copy.reports),
        contested=contested,
        contested_open=waiting,
    )


def _total(session: Session, exam: Exam, copy: Submission) -> CopyTotal | None:
    answers = [a for a in answers_of_exam(session, exam) if a.sheet.submission_id == copy.id]
    by_exercise: dict[int, list[AnswerResult]] = {}
    for result in answer_results(session, exam, answers):
        by_exercise.setdefault(result.answer.sheet.exercise_id, []).append(result)
    return next(iter(copy_totals(exam, by_exercise)), None)
