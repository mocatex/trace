"""Use cases for classes."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.engine.row import Row
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.sql.elements import FunctionFilter

from trace_app.db.models.school_class import SchoolClass, Student
from trace_app.domain.names import clean, fold, student_key
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError


@dataclass(frozen=True)
class ClassSummary:
    school_class: SchoolClass
    student_count: int
    """Students who haven't left."""


def list_classes(session: Session) -> list[ClassSummary]:
    active: FunctionFilter[int] = func.count(expression=Student.id).filter(
        Student.left_at.is_(other=None)
    )
    rows: Sequence[Row[SchoolClass, int]] = session.execute(
        statement=select(SchoolClass, active)
        .outerjoin(target=Student, onclause=Student.class_id == SchoolClass.id)
        .group_by(SchoolClass.id)
    ).all()
    summaries: list[ClassSummary] = [ClassSummary(school_class=c, student_count=n) for c, n in rows]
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


def create_class(session: Session, name: str) -> SchoolClass:
    name: str = clean(text=name)
    _check_name_free(session, name)
    school_class = SchoolClass(name=name)
    session.add(instance=school_class)
    audit.record(session, entity=school_class, action="created", payload={"name": name})
    session.commit()
    return get_class(session, class_id=school_class.id)


def rename_class(session: Session, class_id: int, name: str) -> SchoolClass:
    school_class: SchoolClass = get_class(session, class_id)
    name: str = clean(text=name)
    if name == school_class.name:
        return school_class
    _check_name_free(session, name, ignore_id=class_id)
    audit.record(
        session,
        entity=school_class,
        action="renamed",
        payload={"from": school_class.name, "to": name},
    )
    school_class.name = name
    session.commit()
    return school_class


def _check_name_free(session: Session, name: str, ignore_id: int | None = None) -> None:
    """Names are compared without case and accents: "INF23a" and "inf23a" are the same."""
    for other in session.scalars(statement=select(SchoolClass)):
        if other.id != ignore_id and fold(text=other.name) == fold(text=name):
            raise ConflictError(code="class_name_taken", message=f"A class '{other.name}' exists")
