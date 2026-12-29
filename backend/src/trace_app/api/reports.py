"""/api/exams/{exam_id}/reports: the student reports of an exam (spec §4.7), as a preview while
the exam is in the review."""

from typing import Annotated, Final

from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import StudentNameOut
from trace_app.db.models.exam import Exam
from trace_app.domain.points import Points
from trace_app.services import reports
from trace_app.services.exams import get_exam
from trace_app.services.reports import ReportCopy

router = APIRouter(tags=["reports"], responses=ERROR_RESPONSES)

HEADERS: Final[dict[str, str]] = {
    # Its scripts run as if from another site: a report can't reach TRACE or its data.
    "Content-Security-Policy": "sandbox allow-scripts allow-popups allow-downloads",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


class ReportCopyOut(BaseModel):
    copy_id: int
    copy_number: int
    student: StudentNameOut | None
    variant: str | None
    """ "A", "B", … once more than one variant is in use."""
    points: Points
    max_points: Points
    missing: int
    """Answers without points that count yet."""
    mark: Points | None
    """None while something is missing."""


class ReportsOut(BaseModel):
    message: str
    """From the teacher to the class, in every report; empty: none."""
    copies: list[ReportCopyOut]
    """By copy number."""


class MessageIn(BaseModel):
    message: Annotated[str, Field(max_length=2000)]


@router.get(path="/exams/{exam_id}/reports")
def get_reports(exam_id: int, session: SessionDep) -> ReportsOut:
    exam: Exam = get_exam(session, exam_id)
    return ReportsOut(
        message=exam.report_message,
        copies=[_copy_out(copy) for copy in reports.report_copies(session, exam)],
    )


@router.put(path="/exams/{exam_id}/report-message")
def set_message(exam_id: int, body: MessageIn, session: SessionDep) -> ReportsOut:
    """The teacher's message in every report. 409 `exam_not_in_review`."""
    reports.set_message(session, exam_id, body.message)
    return get_reports(exam_id, session)


@router.get(path="/copies/{copy_id}/report", response_class=HTMLResponse)
def preview_report(copy_id: int, session: SessionDep, data_dir: DataDirDep) -> HTMLResponse:
    """The copy's report as it would be now, marked as a preview. 409 `exam_not_in_review`."""
    return HTMLResponse(content=reports.preview(session, data_dir, copy_id), headers=HEADERS)


def _copy_out(copy: ReportCopy) -> ReportCopyOut:
    student = copy.result.student
    return ReportCopyOut(
        copy_id=copy.total.copy_id,
        copy_number=copy.result.copy_number,
        student=StudentNameOut(
            id=student.id, last_name=student.last_name, first_name=student.first_name
        )
        if student is not None
        else None,
        variant=copy.variant,
        points=copy.total.points,
        max_points=copy.total.max_points,
        missing=copy.total.missing,
        mark=copy.total.mark,
    )
