"""Late exams (spec §4.4): a student who was absent writes the exam later, the same version as the
others or a new variant of their own.

TRACE remembers with the absence who writes later and which version. A new variant can change
like in setup until its first scan arrives (`exams.check_form_content_changeable`), while the
others are being graded or reviewed: nothing refers to it yet, so nothing of theirs changes. For
the scan itself, the exam goes back to the scans (`pseudonymization.back_to_scans`); matching the
copy to the student ends the absence. After the release this works the same way, but what the
others have stays fixed (services/released.py) and the late report comes with its own release.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.absence import Absence
from trace_app.db.models.exam import Exam, ExamForm
from trace_app.db.models.scan import Submission
from trace_app.db.models.school_class import Student
from trace_app.domain.exam_status import ExamStatus
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import (
    LATE_POSSIBLE,
    check_course_active,
    get_exam,
    insert_variant,
)


@dataclass(frozen=True)
class WithoutCopy:
    """A student of the exam's class without a copy: they may write it later."""

    student: Student
    absent: bool
    late_form_id: int | None
    """The version they write later; None: nothing planned."""


def students_without_copy(session: Session, exam_id: int) -> list[WithoutCopy]:
    """By name; without those who left the class, unless they're marked absent."""
    exam: Exam = get_exam(session, exam_id)
    absences: dict[int, Absence] = _absences(session, exam)
    students: Sequence[Student] = session.scalars(
        select(Student)
        .where(
            Student.class_id == exam.course.class_id,
            Student.id.not_in(_with_copy(session, exam)),
        )
        .order_by(Student.last_name, Student.first_name, Student.id)
    ).all()
    return [
        WithoutCopy(
            student=student,
            absent=student.id in absences,
            late_form_id=absences[student.id].late_form_id if student.id in absences else None,
        )
        for student in students
        if student.left_at is None or student.id in absences
    ]


def plan(session: Session, exam_id: int, student_ids: Sequence[int], form_id: int | None) -> None:
    """These students write the version `form_id` later (they're marked absent until then);
    None: they don't any more, and are just absent. All or none: 409 `late_exam_not_possible`
    (before the scans, or once the exam is final), `student_not_in_class`,
    `student_has_copy`."""
    exam: Exam = _open_exam(session, exam_id)
    if form_id is not None and form_id not in {form.id for form in exam.forms}:
        raise NotFoundError(what="form", id=form_id)
    _plan(session, exam, student_ids, form_id)
    session.commit()


def add_variant(
    session: Session, exam_id: int, student_ids: Sequence[int], copy_from: int | None
) -> Exam:
    """A new variant for these students, copied from the form `copy_from` (default: the first)
    as `exams.add_variant` does: a class exam's form becomes variant A, its answers, grades and
    rubrics stay as they are. Errors as `plan`."""
    exam: Exam = _open_exam(session, exam_id)
    form: ExamForm = insert_variant(session, exam, copy_from, late=True)
    _plan(session, exam, student_ids, form.id)
    session.commit()
    return get_exam(session, exam_id)


def _open_exam(session: Session, exam_id: int) -> Exam:
    exam: Exam = get_exam(session, exam_id)
    check_course_active(session, exam)
    if ExamStatus(exam.status) not in LATE_POSSIBLE:
        raise ConflictError(
            code="late_exam_not_possible",
            message=f"Exam {exam.exam_code} is in {exam.status}: nobody can write it later now",
            ids=[exam.id],
        )
    return exam


def _plan(session: Session, exam: Exam, student_ids: Sequence[int], form_id: int | None) -> None:
    in_class: set[int] = set(
        session.scalars(select(Student.id).where(Student.class_id == exam.course.class_id))
    )
    if strangers := [s for s in student_ids if s not in in_class]:
        raise ConflictError(
            code="student_not_in_class",
            message="Only students of the exam's class can write it later",
            ids=strangers,
        )
    with_copy: set[int] = _with_copy(session, exam)
    if wrote := [s for s in student_ids if s in with_copy]:
        raise ConflictError(
            code="student_has_copy",
            message="These students have a copy of the exam already",
            ids=wrote,
        )
    absences: dict[int, Absence] = _absences(session, exam)
    changed: list[int] = []
    for student_id in dict.fromkeys(student_ids):
        absence: Absence | None = absences.get(student_id)
        if absence is None and form_id is not None:
            absence = Absence(exam_id=exam.id, student_id=student_id)
            session.add(instance=absence)
        if absence is not None and absence.late_form_id != form_id:
            absence.late_form_id = form_id
            changed.append(student_id)
    if changed:
        audit.record(
            session,
            entity=exam,
            action="late_exam_planned" if form_id is not None else "late_exam_cancelled",
            payload={"students": [*changed], "form": form_id},
        )


def _with_copy(session: Session, exam: Exam) -> set[int]:
    found = session.scalars(select(Submission.student_id).where(Submission.exam_id == exam.id))
    return {student_id for student_id in found if student_id is not None}


def _absences(session: Session, exam: Exam) -> dict[int, Absence]:
    found = session.scalars(select(Absence).where(Absence.exam_id == exam.id))
    return {absence.student_id: absence for absence in found}
