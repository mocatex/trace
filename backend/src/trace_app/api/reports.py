"""The student reports of an exam (spec §4.7): previews while it's in the review; then the
release, the files, the deadline for contesting, and which reports the teacher has sent."""

from datetime import date, datetime
from typing import Annotated, Final

from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import StudentNameOut
from trace_app.db.models.exam import Exam
from trace_app.db.models.report import Report
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.points import Points
from trace_app.services import release, reports
from trace_app.services.exams import get_exam
from trace_app.services.release import ReportFile
from trace_app.services.reports import ReportCopy

router = APIRouter(tags=["reports"], responses=ERROR_RESPONSES)

HEADERS: Final[dict[str, str]] = {
    # Its scripts run as if from another site: a report can't reach TRACE or its data.
    "Content-Security-Policy": "sandbox allow-scripts allow-popups allow-downloads",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


class ReportOut(BaseModel):
    """A released report's file."""

    model_config = ConfigDict(from_attributes=True)

    file_name: str
    file_deadline: date | None
    """What the file says; differs from the exam's deadline if it was sent before a change."""
    sent_at: datetime | None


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
    report: ReportOut | None
    """None before the release."""


class ReportsOut(BaseModel):
    released_at: datetime | None
    deadline: date | None
    """The last day to contest; None: not set (yet)."""
    message: str
    """From the teacher to the class, in every report; empty: none."""
    hand_in: str
    """Where students hand their veto file in: the teacher's words, or the default."""
    copies: list[ReportCopyOut]
    """By copy number."""


class ReportTextsIn(BaseModel):
    message: Annotated[str, Field(max_length=2000)]
    hand_in: Annotated[str, Field(max_length=500)]
    """Empty: the default text."""


class ReleaseIn(BaseModel):
    deadline: date | None
    """The last day to contest; None: the teacher doesn't know it yet."""


class SentIn(BaseModel):
    sent: bool


@router.get(path="/exams/{exam_id}/reports")
def get_reports(exam_id: int, session: SessionDep) -> ReportsOut:
    exam: Exam = get_exam(session, exam_id)
    released: dict[int, Report] = {r.submission_id: r for r in release.reports_of(session, exam_id)}
    first: Report | None = next(iter(released.values()), None)
    return ReportsOut(
        released_at=first.created_at if first is not None else None,
        deadline=first.deadline if first is not None else None,
        message=exam.report_message,
        hand_in=reports.hand_in_of(exam),
        copies=[
            _copy_out(copy, released.get(copy.total.copy_id))
            for copy in reports.report_copies(session, exam)
        ],
    )


@router.put(path="/exams/{exam_id}/report-texts")
def set_texts(exam_id: int, body: ReportTextsIn, session: SessionDep) -> ReportsOut:
    """The teacher's own texts in every report. 409 `exam_not_in_review`."""
    reports.set_texts(session, exam_id, body.message, body.hand_in)
    return get_reports(exam_id, session)


@router.post(path="/exams/{exam_id}/release")
def release_exam(
    exam_id: int, body: ReleaseIn, session: SessionDep, data_dir: DataDirDep
) -> ReportsOut:
    """Fixes the results and makes every student's report. 409 `review_not_done`,
    `exam_not_in_review`."""
    release.release(session, data_dir, exam_id, body.deadline)
    return get_reports(exam_id, session)


@router.delete(path="/exams/{exam_id}/release")
def take_release_back(exam_id: int, session: SessionDep, data_dir: DataDirDep) -> ReportsOut:
    """Back to the review; the reports are deleted. 409 `reports_sent`, `exam_not_released`."""
    release.take_back(session, data_dir, exam_id)
    return get_reports(exam_id, session)


@router.put(path="/exams/{exam_id}/deadline")
def set_deadline(
    exam_id: int, body: ReleaseIn, session: SessionDep, data_dir: DataDirDep
) -> ReportsOut:
    """Also in the reports not sent yet. 409 `exam_not_released`."""
    release.set_deadline(session, data_dir, exam_id, body.deadline)
    return get_reports(exam_id, session)


@router.get(path="/exams/{exam_id}/reports.zip", response_class=Response)
def download_reports(exam_id: int, session: SessionDep, data_dir: DataDirDep) -> Response:
    """All reports in one file. 409 `exam_not_released`."""
    file: ReportFile = release.all_files(session, data_dir, exam_id)
    return Response(
        content=file.content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{file.name}"'},
    )


@router.put(path="/copies/{copy_id}/report/sent")
def set_sent(copy_id: int, body: SentIn, session: SessionDep, data_dir: DataDirDep) -> ReportsOut:
    """The teacher sent this report, or takes the tick back. 409 `exam_not_released`."""
    exam: Exam = release.set_sent(session, data_dir, copy_id, body.sent)
    return get_reports(exam.id, session)


@router.get(path="/copies/{copy_id}/report", response_class=HTMLResponse)
def get_report(
    copy_id: int, session: SessionDep, data_dir: DataDirDep, download: bool = False
) -> HTMLResponse:
    """The copy's report as the student gets it; in the review a preview of it, as it would be
    now. 409 `exam_not_in_review` before that."""
    exam: Exam = reports.exam_of_copy(session, copy_id)
    if ExamStatus(exam.status) in {ExamStatus.RELEASED, ExamStatus.FINAL}:
        file: ReportFile = release.report_file(session, data_dir, copy_id)
        shown: str = "attachment" if download else "inline"
        named: dict[str, str] = {"Content-Disposition": f'{shown}; filename="{file.name}"'}
        return HTMLResponse(content=file.content, headers=HEADERS | named)
    return HTMLResponse(content=reports.preview(session, data_dir, copy_id), headers=HEADERS)


def _copy_out(copy: ReportCopy, report: Report | None) -> ReportCopyOut:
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
        report=ReportOut.model_validate(obj=report) if report is not None else None,
    )
