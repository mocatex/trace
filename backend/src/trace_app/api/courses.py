"""/api/courses and /api/classes/{class_id}/courses: a class taking a module in a term."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, StringConstraints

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
    class_id: int
    term: str
    module: ModuleOut


@router.get(path="/courses/term-suggestions")
def get_term_suggestions() -> list[str]:
    """For the "new course" form: current school year, current and next semester, next
    school year (e.g. ["2026/27", "HS26", "FS27", "2027/28"])."""
    return suggest_terms(today=datetime.now(tz=UTC).date())  # UTC date: close enough here


@router.get(path="/classes/{class_id}/courses")
def list_courses(class_id: int, session: SessionDep) -> list[CourseOut]:
    """Newest term first, then by module code; terms TRACE doesn't recognize come last."""
    return [
        CourseOut.model_validate(obj=c) for c in courses.list_courses_of_class(session, class_id)
    ]


@router.post(path="/classes/{class_id}/courses", status_code=status.HTTP_201_CREATED)
def create_course(class_id: int, body: NewCourseIn, session: SessionDep) -> CourseOut:
    """409 `course_exists` if the class takes the module in this term already."""
    course: Course = courses.create_course(
        session, class_id, module_id=body.module_id, term=body.term
    )
    return CourseOut.model_validate(obj=course)


@router.put(path="/courses/{course_id}")
def edit_course(course_id: int, body: CourseIn, session: SessionDep) -> CourseOut:
    course: Course = courses.edit_course(
        session, course_id, class_id=body.class_id, module_id=body.module_id, term=body.term
    )
    return CourseOut.model_validate(obj=course)


@router.post(path="/courses/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_courses(body: IdsIn, session: SessionDep) -> None:
    """All or none: 409 `course_has_exams` (with their `ids`) if any has exams (from M2 on)."""
    courses.delete_courses(session, course_ids=body.ids)
