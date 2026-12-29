"""The gradebook of a course (spec §4.9): marks per exam and the module mark."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import StudentNameOut
from trace_app.db.models.exam import Exam
from trace_app.domain.points import Points
from trace_app.services import gradebook
from trace_app.services.gradebook import Gradebook

router = APIRouter(tags=["gradebook"], responses=ERROR_RESPONSES)


class GradebookExamOut(BaseModel):
    id: int
    code: str
    title: str
    exam_date: date
    weight: Points
    """How much it counts for the module mark; 0: not at all."""
    state: Literal["open", "provisional", "final"]
    """open: no marks yet; provisional: the reports are out; final: finished."""


class ModuleMarkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    average: Points
    mark: Points
    """The average, rounded to half marks."""


class GradebookRowOut(BaseModel):
    student: StudentNameOut
    left: bool
    """No longer in the class."""
    marks: dict[int, Points]
    """By exam id; without an exam the student has no report of."""
    module: ModuleMarkOut | None
    """None while no exam counts."""
    missing: int
    """Exams with marks that count, but none of this student."""


class GradebookOut(BaseModel):
    exams: list[GradebookExamOut]
    """Oldest first, without evaluation exams."""
    rows: list[GradebookRowOut]
    """By name."""


class WeightIn(BaseModel):
    weight: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]


@router.get(path="/courses/{course_id}/gradebook")
def get_gradebook(course_id: int, session: SessionDep) -> GradebookOut:
    found: Gradebook = gradebook.gradebook(session, course_id)
    return GradebookOut(
        exams=[_exam_out(exam) for exam in found.exams],
        rows=[
            GradebookRowOut(
                student=StudentNameOut(
                    id=row.student.id,
                    last_name=row.student.last_name,
                    first_name=row.student.first_name,
                ),
                left=row.student.left_at is not None,
                marks=row.marks,
                module=ModuleMarkOut.model_validate(obj=row.module)
                if row.module is not None
                else None,
                missing=row.missing,
            )
            for row in found.rows
        ],
    )


@router.put(path="/exams/{exam_id}/weight")
def set_weight(exam_id: int, body: WeightIn, session: SessionDep) -> GradebookOut:
    """How much the exam counts for the module mark. 409 `class_archived`, `module_archived`."""
    exam: Exam = gradebook.set_weight(session, exam_id, body.weight)
    return get_gradebook(exam.course_id, session)


def _exam_out(exam: Exam) -> GradebookExamOut:
    return GradebookExamOut(
        id=exam.id,
        code=exam.exam_code,
        title=exam.title,
        exam_date=exam.exam_date,
        weight=exam.weight,
        state="final" if gradebook.is_final(exam) else "provisional" if exam.released else "open",
    )
