"""The gradebook of a course (spec §4.9): marks per exam and the module mark; and the same for one
student in all their courses."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from trace_app.api.classes import ClassRefOut
from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import StudentNameOut
from trace_app.db.models.exam import Exam
from trace_app.domain.points import Points
from trace_app.services import gradebook
from trace_app.services.gradebook import Gradebook
from trace_app.services.student_marks import StudentCourse, StudentExam, student_marks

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


class ContestedOut(BaseModel):
    """A contested exercise, graded again and compared."""

    label: str
    reason: str
    """The student's words."""
    before: Points | None
    after: Points | None


class StudentResultOut(BaseModel):
    copy_id: int
    points: Points
    max_points: Points
    mark: Points | None
    final_report: bool
    """There is a final report besides the first one."""
    contested: list[ContestedOut]
    contested_open: int
    """Contested exercises not compared yet: only how many, as they are graded again without
    knowing whose they are."""


class StudentExamOut(BaseModel):
    exam: GradebookExamOut
    result: StudentResultOut | None
    """None: no report of this student."""


class StudentCourseOut(BaseModel):
    id: int
    module_code: str
    term: str
    exams: list[StudentExamOut]
    """Oldest first, without evaluation exams."""
    module: ModuleMarkOut | None
    missing: int


class StudentPanelOut(BaseModel):
    student: StudentNameOut
    left: bool
    school_class: ClassRefOut
    courses: list[StudentCourseOut]
    """Newest term first; only courses with exams."""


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


@router.get(path="/students/{student_id}/marks")
def get_student_marks(student_id: int, session: SessionDep) -> StudentPanelOut:
    """Their marks in every course of the class, with the reports and what they contested."""
    found = student_marks(session, student_id)
    return StudentPanelOut(
        student=StudentNameOut(
            id=found.student.id,
            last_name=found.student.last_name,
            first_name=found.student.first_name,
        ),
        left=found.student.left_at is not None,
        school_class=ClassRefOut.model_validate(obj=found.student.school_class),
        courses=[_course_out(c) for c in found.courses],
    )


def _course_out(found: StudentCourse) -> StudentCourseOut:
    module = found.row.module
    return StudentCourseOut(
        id=found.course.id,
        module_code=found.course.module.code,
        term=found.course.term,
        exams=[StudentExamOut(exam=_exam_out(e.exam), result=_result_out(e)) for e in found.exams],
        module=ModuleMarkOut.model_validate(obj=module) if module is not None else None,
        missing=found.row.missing,
    )


def _result_out(found: StudentExam) -> StudentResultOut | None:
    if found.total is None:
        return None
    return StudentResultOut(
        copy_id=found.total.copy_id,
        points=found.total.points,
        max_points=found.total.max_points,
        mark=found.total.mark,
        final_report=found.final_report,
        contested=[
            ContestedOut(
                label=c.item.exercise.label,
                reason=c.item.reason,
                before=c.points.before if c.points is not None else None,
                after=c.points.after if c.points is not None else None,
            )
            for c in found.contested
        ],
        contested_open=found.contested_open,
    )


def _exam_out(exam: Exam) -> GradebookExamOut:
    return GradebookExamOut(
        id=exam.id,
        code=exam.exam_code,
        title=exam.title,
        exam_date=exam.exam_date,
        weight=exam.weight,
        state="final" if gradebook.is_final(exam) else "provisional" if exam.released else "open",
    )
