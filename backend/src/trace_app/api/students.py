"""/api/students: editing a student; leaving, rejoining and removing (several at once)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, StringConstraints

from trace_app.api.common import IdsIn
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


@router.post(path="/leave", status_code=status.HTTP_204_NO_CONTENT)
def leave_class(body: IdsIn, session: SessionDep) -> None:
    """Mark students as having left their class (shown greyed out; their data stays)."""
    students.set_left(session, student_ids=body.ids, left=True)


@router.post(path="/rejoin", status_code=status.HTTP_204_NO_CONTENT)
def rejoin_class(body: IdsIn, session: SessionDep) -> None:
    students.set_left(session, student_ids=body.ids, left=False)


@router.post(path="/remove", status_code=status.HTTP_204_NO_CONTENT)
def remove_students(body: IdsIn, session: SessionDep) -> None:
    """All or none: 409 `student_has_exam_data` (with their `ids`) if any has exam data;
    mark those as left instead."""
    students.remove_students(session, student_ids=body.ids)
