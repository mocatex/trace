"""/api/courses and /api/classes/{class_id}/courses: a class taking a module in a term."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from trace_app.api.classes import ClassRefOut
from trace_app.api.common import IdsIn
from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.modules import ModuleOut
from trace_app.db.models.course import Course
from trace_app.domain.terms import suggest_terms
from trace_app.services import courses

router = APIRouter(tags=["courses"], responses=ERROR_RESPONSES)

Term = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]


class NewCourseIn(BaseModel):
    module_id: int
    term: Term
    """A school year ("2026/27"), a semester ("HS26") or any other text."""


class CourseIn(NewCourseIn):
    class_id: int
    """Can change while the course has no exams (from M2 on: otherwise 409)."""


class CourseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    term: str
    school_class: ClassRefOut
    module: ModuleOut


@router.get(path="/courses/term-suggestions")
def get_term_suggestions() -> list[str]:
    """For the "new course" form: current school year, current and next semester, next
    school year (e.g. ["2026/27", "HS26", "FS27", "2027/28"])."""
    return suggest_terms(today=datetime.now(tz=UTC).date())  # UTC date: close enough here


@router.get(path="/courses")
def list_courses(session: SessionDep, archived: bool = False) -> list[CourseOut]:
    """All courses of the active classes, or with `?archived=true` those of the archived
    classes. Newest term first, then by class and module; unrecognized terms come last."""
    return _out(rows=courses.list_courses(session, archived=archived))


@router.get(path="/classes/{class_id}/courses")
def list_courses_of_class(class_id: int, session: SessionDep) -> list[CourseOut]:
    """Sorted like `GET /courses`."""
    return _out(rows=courses.list_courses_of_class(session, class_id))


@router.get(path="/modules/{module_id}/courses")
def list_courses_of_module(module_id: int, session: SessionDep) -> list[CourseOut]:
    """Every class that takes or took the module, archived classes included; sorted like
    `GET /courses`."""
    return _out(rows=courses.list_courses_of_module(session, module_id))


@router.get(path="/courses/{course_id}")
def get_course(course_id: int, session: SessionDep) -> CourseOut:
    return CourseOut.model_validate(obj=courses.get_course(session, course_id))


@router.post(path="/classes/{class_id}/courses", status_code=status.HTTP_201_CREATED)
def create_course(class_id: int, body: NewCourseIn, session: SessionDep) -> CourseOut:
    """409 `course_exists` if the class takes the module in this term already,
    `module_archived` if the module is archived."""
    course: Course = courses.create_course(
        session, class_id, module_id=body.module_id, term=body.term
    )
    return CourseOut.model_validate(obj=course)


@router.put(path="/courses/{course_id}")
def edit_course(course_id: int, body: CourseIn, session: SessionDep) -> CourseOut:
    """A course with exams keeps its class and module (409 `course_locked_by_exams`)."""
    course: Course = courses.edit_course(
        session, course_id, class_id=body.class_id, module_id=body.module_id, term=body.term
    )
    return CourseOut.model_validate(obj=course)


def _out(rows: list[Course]) -> list[CourseOut]:
    return [CourseOut.model_validate(obj=c) for c in rows]


@router.post(path="/courses/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_courses(body: IdsIn, session: SessionDep) -> None:
    """All or none: 409 `course_has_exams` (with their `ids`) if any has exams."""
    courses.delete_courses(session, course_ids=body.ids)
