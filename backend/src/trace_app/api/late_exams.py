"""Late exams: who was absent and writes the exam later, and which version of it."""

from typing import Annotated

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.exams import ExamOut, exam_out
from trace_app.services import late_exams

router = APIRouter(tags=["late exams"], responses=ERROR_RESPONSES)

StudentIds = Annotated[list[int], Field(min_length=1, max_length=500)]


class LateStudentOut(BaseModel):
    """A student of the exam's class without a copy."""

    id: int
    last_name: str
    first_name: str
    absent: bool
    late_form_id: int | None
    """The version they write later; None: nothing planned."""


@router.get(path="/exams/{exam_id}/late-students")
def list_late_students(exam_id: int, session: SessionDep) -> list[LateStudentOut]:
    """Every student without a copy, by name: those who write the exam later, and those who
    could."""
    return [
        LateStudentOut(
            id=found.student.id,
            last_name=found.student.last_name,
            first_name=found.student.first_name,
            absent=found.absent,
            late_form_id=found.late_form_id,
        )
        for found in late_exams.students_without_copy(session, exam_id)
    ]


class LatePlanIn(BaseModel):
    student_ids: StudentIds
    form_id: int | None
    """The version they write; None: they don't write it any more (just absent)."""


@router.put(path="/exams/{exam_id}/late-students", status_code=status.HTTP_204_NO_CONTENT)
def plan_late_exam(exam_id: int, body: LatePlanIn, session: SessionDep) -> Response:
    """All or none. 409 `late_exam_not_possible`, `student_not_in_class`, `student_has_copy`."""
    late_exams.plan(session, exam_id, body.student_ids, body.form_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


class LateVariantIn(BaseModel):
    student_ids: StudentIds
    copy_from: int | None = None
    """The form to copy; None: the first form."""


@router.post(path="/exams/{exam_id}/late-variants", status_code=status.HTTP_201_CREATED)
def add_late_variant(exam_id: int, body: LateVariantIn, session: SessionDep) -> ExamOut:
    """A new variant for these students, also while the others are graded or reviewed; its
    exercises can change until its first scan arrives. Errors as above, and those of
    `POST /exams/{id}/variants`."""
    return exam_out(
        session, late_exams.add_variant(session, exam_id, body.student_ids, body.copy_from)
    )
