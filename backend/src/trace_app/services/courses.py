"""Use cases for courses: a class taking a module in a term."""

from collections.abc import Sequence
from datetime import date

from sqlalchemy import select
from sqlalchemy.engine.result import ScalarResult
from sqlalchemy.orm import Session, joinedload

from trace_app.db.models.course import Course
from trace_app.domain.json import JSONObject
from trace_app.domain.names import clean, fold
from trace_app.domain.terms import term_start
from trace_app.services import audit
from trace_app.services.batch import delete_all_or_nothing, get_all
from trace_app.services.classes import get_active_class, get_class
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.modules import get_module


def list_courses_of_class(session: Session, class_id: int) -> list[Course]:
    """Newest term first; within a term by module code; unrecognized terms last."""
    get_class(session, class_id)  # 404s for an unknown class
    courses: Sequence[Course] = session.scalars(
        statement=select(Course)
        .where(Course.class_id == class_id)
        .options(joinedload(Course.module))
    ).all()
    return sorted(courses, key=_sort_key)


def get_course(session: Session, course_id: int) -> Course:
    course: Course | None = session.get(entity=Course, ident=course_id)
    if course is None:
        raise NotFoundError(what="course", id=course_id)
    return course


def create_course(session: Session, class_id: int, module_id: int, term: str) -> Course:
    get_active_class(session, class_id)  # 404 if they don't exist, 409 if archived
    get_module(session, module_id)
    term: str = clean(text=term)
    _check_not_taken(session, class_id, module_id, term)
    course = Course(class_id=class_id, module_id=module_id, term=term)
    session.add(instance=course)
    audit.record(session, entity=course, action="created", payload=_fields(course))
    session.commit()
    return course


def edit_course(
    session: Session, course_id: int, class_id: int, module_id: int, term: str
) -> Course:
    """Class, module and term can change while the course has no exams (checked from M2 on,
    when exams exist)."""
    course: Course = get_course(session, course_id)
    get_active_class(session, course.class_id)
    get_active_class(session, class_id)  # where it moves to (often the same class)
    get_module(session, module_id)
    term: str = clean(text=term)
    old: JSONObject = _fields(course)
    new: JSONObject = {"class_id": class_id, "module_id": module_id, "term": term}
    changes: JSONObject = {k: {"from": old[k], "to": v} for k, v in new.items() if old[k] != v}
    if not changes:
        return course
    _check_not_taken(session, class_id, module_id, term, ignore_id=course_id)
    course.class_id, course.module_id, course.term = class_id, module_id, term
    audit.record(session, entity=course, action="edited", payload=changes)
    session.commit()
    session.refresh(instance=course)  # loaded objects survive a commit: reload class and module
    return course


def delete_courses(session: Session, course_ids: Sequence[int]) -> None:
    """All of them, or none. Only courses without exams (the database refuses otherwise,
    from M2 on) and not in an archived class."""
    rows: list[Course] = get_all(session, model=Course, ids=course_ids, what="course")
    for class_id in dict.fromkeys(c.class_id for c in rows):
        get_active_class(session, class_id)
    delete_all_or_nothing(
        session,
        rows=rows,
        payload=_fields,
        blocked=lambda ids: ConflictError(
            code="course_has_exams", message="Courses with exams can't be deleted", ids=ids
        ),
    )


def _check_not_taken(
    session: Session, class_id: int, module_id: int, term: str, ignore_id: int | None = None
) -> None:
    """The same class can take the same module only once per term ("hs26" = "HS26")."""
    candidates: ScalarResult[Course] = session.scalars(
        statement=select(Course).where(Course.class_id == class_id, Course.module_id == module_id)
    )
    for other in candidates:
        if other.id != ignore_id and fold(text=other.term) == fold(text=term):
            raise ConflictError(
                code="course_exists", message=f"The class takes this module in {other.term} already"
            )


def _sort_key(course: Course) -> tuple[bool, int, str]:
    start: date | None = term_start(course.term)
    newest_first: int = -start.toordinal() if start is not None else 0
    return (start is None, newest_first, fold(text=course.module.code))


def _fields(course: Course) -> JSONObject:
    return {"class_id": course.class_id, "module_id": course.module_id, "term": course.term}
