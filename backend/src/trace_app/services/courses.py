"""Use cases for courses: a class taking a module in a term."""

from collections.abc import Sequence
from datetime import date

from sqlalchemy import Select, select
from sqlalchemy.engine.result import ScalarResult
from sqlalchemy.orm import Session, joinedload
from sqlalchemy.sql.elements import BinaryExpression

from trace_app.db.base import WITH_TRASH
from trace_app.db.models.course import Course
from trace_app.db.models.exam import Exam
from trace_app.db.models.school_class import SchoolClass
from trace_app.domain.json import JSONObject
from trace_app.domain.names import clean, fold
from trace_app.domain.terms import term_start
from trace_app.services import audit
from trace_app.services.batch import delete_all_or_nothing, get_all
from trace_app.services.classes import get_active_class, get_class
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.modules import get_active_module, get_module


def list_courses(session: Session, archived: bool = False) -> list[Course]:
    """All courses of the active classes, or with `archived` those of the archived classes.
    Newest term first, then by class and module; unrecognized terms last."""
    is_archived: BinaryExpression[bool] = SchoolClass.archived_at.is_not(other=None)
    return _sorted(
        session,
        statement=select(Course)
        .join(target=Course.school_class)
        .where(is_archived if archived else ~is_archived),
    )


def list_courses_of_class(session: Session, class_id: int) -> list[Course]:
    get_class(session, class_id)  # 404s for an unknown class
    return _sorted(session, statement=select(Course).where(Course.class_id == class_id))


def list_courses_of_module(session: Session, module_id: int) -> list[Course]:
    """Every class that takes or took the module, archived classes included."""
    get_module(session, module_id)  # 404s for an unknown module
    return _sorted(session, statement=select(Course).where(Course.module_id == module_id))


def get_course(session: Session, course_id: int) -> Course:
    course: Course | None = session.get(entity=Course, ident=course_id)
    if course is None:
        raise NotFoundError(what="course", id=course_id)
    return course


def create_course(session: Session, class_id: int, module_id: int, term: str) -> Course:
    get_active_class(session, class_id)  # 404 if they don't exist, 409 if archived
    get_active_module(session, module_id)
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
    """Class, module and term can change while the course has no exams; afterwards only the
    term (409 `course_locked_by_exams`): its exams were written by that class in that module."""
    course: Course = get_course(session, course_id)
    get_active_class(session, course.class_id)
    get_active_class(session, class_id)  # where it moves to (often the same class)
    if module_id != course.module_id:
        get_active_module(session, module_id)  # an archived module can't be chosen anew
    else:
        get_module(session, module_id)
    term: str = clean(text=term)
    old: JSONObject = _fields(course)
    new: JSONObject = {"class_id": class_id, "module_id": module_id, "term": term}
    changes: JSONObject = audit.changes(old=old, new=new)
    if not changes:
        return course
    if ("class_id" in changes or "module_id" in changes) and _has_exams(session, course_id):
        raise ConflictError(
            code="course_locked_by_exams",
            message="A course with exams keeps its class and module; only its term can change",
            ids=[course_id],
        )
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


def _has_exams(session: Session, course_id: int) -> bool:
    """Also in the trash: they may be restored."""
    return (
        session.scalar(
            statement=select(Exam.id).where(Exam.course_id == course_id).limit(1),
            execution_options=WITH_TRASH,
        )
        is not None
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


def _sorted(session: Session, statement: Select[Course]) -> list[Course]:
    """Run `statement` with class and module loaded, sorted for lists."""
    courses: Sequence[Course] = session.scalars(
        statement=statement.options(joinedload(Course.module), joinedload(Course.school_class))
    ).all()
    return sorted(courses, key=_sort_key)


def _sort_key(course: Course) -> tuple[bool, int, str, str, str]:
    """Newest term first, then by class name and module code; unrecognized terms last.

    Terms that start on the same day ("2026/27" and "HS26") stay apart: each term forms
    its own block, ordered by its text.
    """
    start: date | None = term_start(course.term)
    newest_first: int = -start.toordinal() if start is not None else 0
    return (
        start is None,
        newest_first,
        fold(text=course.term),
        fold(text=course.school_class.name),
        fold(text=course.module.code),
    )


def _fields(course: Course) -> JSONObject:
    return {"class_id": course.class_id, "module_id": course.module_id, "term": course.term}
