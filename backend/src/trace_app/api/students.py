"""/api/students: editing, leaving and rejoining, removing a student."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.db.models.school_class import Student
from trace_app.services import students

router = APIRouter(prefix="/students", tags=["students"], responses=ERROR_RESPONSES)

PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
StudentNumber = Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)]


class StudentIn(BaseModel):
    last_name: PersonName
    first_name: PersonName
    student_number: StudentNumber | None = None


class StudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    class_id: int
    last_name: str
    first_name: str
    student_number: str | None
    left_at: datetime | None
    """Set if the student left the class: shown greyed out, skipped by new exams."""


@router.put(path="/{student_id}")
def edit_student(student_id: int, body: StudentIn, session: SessionDep) -> StudentOut:
    student: Student = students.edit_student(
        session,
        student_id,
        last_name=body.last_name,
        first_name=body.first_name,
        student_number=body.student_number,
    )
    return StudentOut.model_validate(obj=student)


@router.post(path="/{student_id}/leave")
def leave_class(student_id: int, session: SessionDep) -> StudentOut:
    return StudentOut.model_validate(obj=students.set_left(session, student_id, left=True))


@router.post(path="/{student_id}/rejoin")
def rejoin_class(student_id: int, session: SessionDep) -> StudentOut:
    return StudentOut.model_validate(obj=students.set_left(session, student_id, left=False))


@router.delete(path="/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_student(student_id: int, session: SessionDep) -> None:
    """Only while the student has no exam data (409 otherwise: mark them as left instead)."""
    students.remove_student(session, student_id)
