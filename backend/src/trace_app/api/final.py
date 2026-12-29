"""Finishing an exam (spec §4.9), the overview of the final results, and the final reports."""

from datetime import datetime

from fastapi import APIRouter, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict

from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import StudentNameOut
from trace_app.api.reports import SentIn, file_response, zip_response
from trace_app.db.models.exam import Exam
from trace_app.domain.points import Points, PositivePoints
from trace_app.services import final, matching
from trace_app.services.exams import get_exam
from trace_app.services.final import FinalCopy

router = APIRouter(tags=["final"], responses=ERROR_RESPONSES)


class FinalAnswerOut(BaseModel):
    exercise_id: int
    label: str
    max_points: PositivePoints
    points: Points | None
    vetoed: bool
    """Graded again after a veto."""


class FinalReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    file_name: str
    sent_at: datetime | None


class FinalCopyOut(BaseModel):
    copy_id: int
    student: StudentNameOut
    variant: str | None
    """ "A", "B", … once more than one variant is in use."""
    answers: list[FinalAnswerOut]
    """In the exam's order."""
    points: Points
    max_points: Points
    mark: Points | None
    contested: bool
    """The student contested something: only their final report says anything new."""
    report: FinalReportOut


class FinalOut(BaseModel):
    copies: list[FinalCopyOut]
    """By copy number; none before the exam is finished."""
    absent: list[StudentNameOut]
    """Didn't write the exam; none before the exam is finished either."""


@router.get(path="/exams/{exam_id}/final")
def get_final(exam_id: int, session: SessionDep) -> FinalOut:
    get_exam(session, exam_id)
    copies: list[FinalCopy] = final.overview(session, exam_id)
    return FinalOut(
        copies=[_copy_out(copy) for copy in copies],
        absent=[
            StudentNameOut(id=s.id, last_name=s.last_name, first_name=s.first_name)
            for s in matching.absent_students(session, exam_id)
        ]
        if copies
        else [],
    )


@router.post(path="/exams/{exam_id}/final")
def finish_exam(exam_id: int, session: SessionDep, data_dir: DataDirDep) -> FinalOut:
    """The results are final, the final reports are made, and the exam is read-only. 409
    `vetoes_open`, `vetoes_not_compared`, `late_exam_open`, `exam_not_released`, `exam_final`."""
    final.finish(session, data_dir, exam_id)
    return get_final(exam_id, session)


@router.delete(path="/exams/{exam_id}/final")
def reopen_exam(exam_id: int, session: SessionDep, data_dir: DataDirDep) -> FinalOut:
    """Back to released; the final reports are deleted. 409 `exam_not_final`."""
    final.reopen(session, data_dir, exam_id)
    return get_final(exam_id, session)


@router.put(path="/copies/{copy_id}/final-report/sent")
def set_final_sent(copy_id: int, body: SentIn, session: SessionDep) -> FinalOut:
    """409 `exam_not_final`."""
    exam: Exam = final.set_sent(session, copy_id, body.sent)
    return get_final(exam.id, session)


@router.put(path="/exams/{exam_id}/final-reports/sent")
def set_all_final_sent(exam_id: int, body: SentIn, session: SessionDep) -> FinalOut:
    """Of everyone who contested something. 409 `exam_not_final`."""
    final.set_contested_sent(session, exam_id, body.sent)
    return get_final(exam_id, session)


@router.get(path="/exams/{exam_id}/final-reports.zip", response_class=Response)
def download_final_reports(exam_id: int, session: SessionDep, data_dir: DataDirDep) -> Response:
    """All final reports in one file. 409 `exam_not_final`."""
    return zip_response(final.all_files(session, data_dir, exam_id))


@router.get(path="/copies/{copy_id}/final-report", response_class=HTMLResponse)
def get_final_report(
    copy_id: int, session: SessionDep, data_dir: DataDirDep, download: bool = False
) -> HTMLResponse:
    """404 before the exam is finished."""
    return file_response(final.report_file(session, data_dir, copy_id), download)


def _copy_out(found: FinalCopy) -> FinalCopyOut:
    student = found.copy.result.student
    assert student is not None  # finishing named their report after them
    total = found.copy.total
    return FinalCopyOut(
        copy_id=total.copy_id,
        student=StudentNameOut(
            id=student.id, last_name=student.last_name, first_name=student.first_name
        ),
        variant=found.copy.variant,
        answers=[
            FinalAnswerOut(
                exercise_id=result.answer.sheet.exercise_id,
                label=result.answer.sheet.exercise.label,
                max_points=result.answer.sheet.exercise.max_points,
                points=result.counting_points,
                vetoed=result.own is not None and result.own.kind == "veto_regrade",
            )
            for result in found.answers
        ],
        points=total.points,
        max_points=total.max_points,
        mark=total.mark,
        contested=found.contested,
        report=FinalReportOut.model_validate(obj=found.report),
    )
