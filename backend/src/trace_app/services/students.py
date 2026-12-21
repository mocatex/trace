"""Use cases for students: add, edit, leave and rejoin, remove, import a pasted list."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.school_class import SchoolClass, Student
from trace_app.domain.json import JSONObject
from trace_app.domain.names import clean, student_key
from trace_app.domain.student_list import StudentList, parse_student_list
from trace_app.services import audit
from trace_app.services.batch import delete_all_or_nothing, get_all
from trace_app.services.classes import get_active_class
from trace_app.services.errors import ConflictError, NotFoundError


def get_student(session: Session, student_id: int) -> Student:
    student: Student | None = session.get(entity=Student, ident=student_id)
    if student is None:
        raise NotFoundError(what="student", id=student_id)
    return student


def add_student(
    session: Session,
    class_id: int,
    last_name: str,
    first_name: str,
    student_number: str | None = None,
) -> Student:
    get_active_class(session, class_id)  # 404 if it doesn't exist, 409 if archived
    last_name, first_name = clean(text=last_name), clean(text=first_name)
    _check_not_in_class(session, class_id, last_name, first_name)
    student = Student(
        class_id=class_id,
        last_name=last_name,
        first_name=first_name,
        student_number=_clean_number(student_number),
    )
    session.add(instance=student)
    audit.record(session, entity=student, action="created", payload=_names(student))
    session.commit()
    return student


def edit_student(
    session: Session,
    student_id: int,
    last_name: str,
    first_name: str,
    student_number: str | None,
) -> Student:
    student: Student = get_student(session, student_id)
    get_active_class(session, student.class_id)
    last_name, first_name = clean(text=last_name), clean(text=first_name)
    student_number: str | None = _clean_number(student_number)
    old: JSONObject = _names(student)
    new: JSONObject = {
        "last_name": last_name,
        "first_name": first_name,
        "student_number": student_number,
    }
    changes: JSONObject = {k: {"from": old[k], "to": v} for k, v in new.items() if old[k] != v}
    if not changes:
        return student
    _check_not_in_class(session, student.class_id, last_name, first_name, ignore=student)
    student.last_name = last_name
    student.first_name = first_name
    student.student_number = student_number
    audit.record(session, entity=student, action="edited", payload=changes)
    session.commit()
    return student


def set_left(session: Session, student_ids: Sequence[int], left: bool) -> None:
    """Mark students as having left their class, or undo it; their data stays. Students
    already in that state stay as they are."""
    for student in _get_changeable(session, student_ids):
        if left == (student.left_at is not None):
            continue
        student.left_at = utc_now() if left else None
        audit.record(session, entity=student, action="left" if left else "rejoined")
    session.commit()


def remove_students(session: Session, student_ids: Sequence[int]) -> None:
    """All of them, or none. Only students without exam data: the database refuses to delete
    a student that exam data refers to (spec §6). Such students can be marked as left."""
    delete_all_or_nothing(
        session,
        rows=_get_changeable(session, student_ids),
        payload=_names,
        blocked=lambda ids: ConflictError(
            code="student_has_exam_data",
            message="Students with exam data can't be removed; mark them as left instead",
            ids=ids,
        ),
    )


@dataclass(frozen=True)
class ImportResult:
    plan: StudentList
    created: list[Student]


def import_students(session: Session, class_id: int, text: str, dry_run: bool) -> ImportResult:
    """Read a pasted list. With `dry_run`, only report what would be added and which lines
    would be skipped (for the preview); otherwise add the students."""
    school_class: SchoolClass = get_active_class(session, class_id)
    plan: StudentList = parse_student_list(
        text, existing=[(s.last_name, s.first_name) for s in school_class.students]
    )
    if dry_run:
        return ImportResult(plan=plan, created=[])
    created: list[Student] = []
    for listed in plan.students:
        student = Student(
            class_id=class_id,
            last_name=listed.last_name,
            first_name=listed.first_name,
            student_number=listed.student_number,
        )
        session.add(instance=student)
        audit.record(
            session,
            entity=student,
            action="created",
            payload={**_names(student), "source": "import"},
        )
        created.append(student)
    session.commit()
    return ImportResult(plan=plan, created=created)


def _get_changeable(session: Session, student_ids: Sequence[int]) -> list[Student]:
    """The students (404 for an unknown id), if none of their classes is archived (409)."""
    students: list[Student] = get_all(session, model=Student, ids=student_ids, what="student")
    for class_id in dict.fromkeys(s.class_id for s in students):
        get_active_class(session, class_id)
    return students


def _check_not_in_class(
    session: Session,
    class_id: int,
    last_name: str,
    first_name: str,
    ignore: Student | None = None,
) -> None:
    """Names are compared without case and accents ("Müller" is "muller")."""
    key: tuple[str, str] = student_key(last_name, first_name)
    for other in session.scalars(statement=select(Student).where(Student.class_id == class_id)):
        if other is not ignore and student_key(other.last_name, other.first_name) == key:
            raise ConflictError(
                code="student_exists",
                message=f"{other.first_name} {other.last_name} is already in this class",
            )


def _clean_number(student_number: str | None) -> str | None:
    """An empty or blank student number counts as none."""
    if student_number is None:
        return None
    return clean(text=student_number) or None


def _names(student: Student) -> JSONObject:
    return {
        "last_name": student.last_name,
        "first_name": student.first_name,
        "student_number": student.student_number,
    }
