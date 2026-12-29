"""Use cases for classes."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import ScalarSelect, func, select
from sqlalchemy.engine.row import Row
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import BinaryExpression

from trace_app.db.base import WITH_TRASH
from trace_app.db.models.course import Course
from trace_app.db.models.exam import Exam
from trace_app.db.models.school_class import SchoolClass, Student
from trace_app.domain.names import clean, fold, student_key
from trace_app.services import audit, batch
from trace_app.services.batch import get_all
from trace_app.services.errors import ConflictError, NotFoundError


@dataclass(frozen=True)
class ClassSummary:
    school_class: SchoolClass
    student_count: int
    """Students who haven't left."""
    course_count: int
    exam_count: int


def list_classes(session: Session, archived: bool = False) -> list[ClassSummary]:
    """The active classes, or with `archived` the archived ones; sorted by name."""
    students: ScalarSelect[int] = (
        select(func.count(expression=Student.id))
        .where(Student.class_id == SchoolClass.id, Student.left_at.is_(other=None))
        .scalar_subquery()
    )
    courses: ScalarSelect[int] = (
        select(func.count(expression=Course.id))
        .where(Course.class_id == SchoolClass.id)
        .scalar_subquery()
    )
    exams: ScalarSelect[int] = (
        select(func.count(expression=Exam.id))
        .join(target=Exam.course)
        .where(Course.class_id == SchoolClass.id)
        .correlate(SchoolClass)
        .scalar_subquery()
    )
    is_archived: BinaryExpression[bool] = SchoolClass.archived_at.is_not(other=None)
    rows: Sequence[Row[SchoolClass, int, int, int]] = session.execute(
        statement=select(SchoolClass, students, courses, exams).where(
            is_archived if archived else ~is_archived
        )
    ).all()
    summaries: list[ClassSummary] = [
        ClassSummary(school_class=c, student_count=s, course_count=n, exam_count=e)
        for c, s, n, e in rows
    ]
    return sorted(summaries, key=lambda s: fold(text=s.school_class.name))


def get_class(session: Session, class_id: int) -> SchoolClass:
    """The class with its students, sorted by last name (students who left included)."""
    school_class: SchoolClass | None = session.scalars(
        statement=select(SchoolClass)
        .where(SchoolClass.id == class_id)
        .options(selectinload(SchoolClass.students))
        .execution_options(populate_existing=True)  # fresh list, even if loaded before
    ).one_or_none()
    if school_class is None:
        raise NotFoundError(what="class", id=class_id)
    school_class.students.sort(key=lambda s: student_key(s.last_name, s.first_name))
    return school_class


def get_active_class(session: Session, class_id: int) -> SchoolClass:
    """The class, for a change (404 if unknown): an archived class is read-only (409
    `class_archived`). Loads only the class, not its students: every change of an exam
    checks this, the rubric's saving as you type included."""
    school_class: SchoolClass | None = session.get(entity=SchoolClass, ident=class_id)
    if school_class is None:
        raise NotFoundError(what="class", id=class_id)
    if school_class.archived_at is not None:
        raise ConflictError(
            code="class_archived",
            message=f"Class {school_class.name} is archived: unarchive it first",
            ids=[class_id],
        )
    return school_class


def create_class(session: Session, name: str) -> SchoolClass:
    name: str = clean(text=name)
    _check_name_free(session, name)
    school_class = SchoolClass(name=name)
    session.add(instance=school_class)
    audit.record(session, entity=school_class, action="created", payload={"name": name})
    session.commit()
    return get_class(session, class_id=school_class.id)


def rename_class(session: Session, class_id: int, name: str) -> SchoolClass:
    """Returns the class with its students, like `get_class`."""
    school_class: SchoolClass = get_active_class(session, class_id)
    name: str = clean(text=name)
    if name == school_class.name:
        return get_class(session, class_id)
    _check_name_free(session, name, ignore_id=class_id)
    audit.record(
        session,
        entity=school_class,
        action="renamed",
        payload=audit.changes(old={"name": school_class.name}, new={"name": name}),
    )
    school_class.name = name
    session.commit()
    return get_class(session, class_id)


def set_archived(session: Session, class_ids: Sequence[int], archived: bool) -> None:
    """Archive classes, or unarchive them. Classes already in that state stay as they are."""
    rows: list[SchoolClass] = get_all(session, model=SchoolClass, ids=class_ids, what="class")
    batch.set_archived(session, rows=rows, archived=archived)


def _check_name_free(session: Session, name: str, ignore_id: int | None = None) -> None:
    """Names are compared without case and accents: "INF23a" and "inf23a" are the same. A name
    in the trash stays taken, so the class can be restored."""
    for other in session.scalars(statement=select(SchoolClass), execution_options=WITH_TRASH):
        if other.id != ignore_id and fold(text=other.name) == fold(text=name):
            raise ConflictError(
                code="class_name_taken" if other.trash_id is None else "class_name_in_trash",
                message=f"A class '{other.name}' exists",
            )
