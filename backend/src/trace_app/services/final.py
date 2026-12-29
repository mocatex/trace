"""Finishing an exam (spec §4.9): once every contested answer is graded again and compared, the
results are final. Every student gets a final report: without the form to contest, and with what
was graded again. Everything is read-only then, except for ticking off which of these reports
were sent; the teacher can open the exam again, which deletes them.

Like the first reports, a missing file is made again from the database when it's needed.
"""

import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.exam import Exam
from trace_app.db.models.report import Report
from trace_app.db.models.scan import Submission
from trace_app.db.models.veto import VetoItem
from trace_app.domain.exam_settings import as_language
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.json import JSONValue
from trace_app.domain.report_files import report_file_name
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_course_active, check_status_change, get_exam, set_status
from trace_app.services.grading_results import AnswerResult, answers_by_exercise
from trace_app.services.release import ReportFile, exam_with_reports, zipped
from trace_app.services.reports import ReportCopy, make_final_reports, report_copies
from trace_app.services.veto_items import items_of, regraded
from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import remove_folder, write_atomic

KIND: Final = "final"


def finish(session: Session, data_dir: DataDir, exam_id: int) -> None:
    """The results are final, and everyone's final report is made. 409 `vetoes_open` while a
    contested answer isn't graded again, `vetoes_not_compared` before the teacher has seen the
    old points, `late_exam_open` while a late exam is on its way, `exam_not_released`,
    `exam_final`. Commits."""
    exam: Exam = exam_with_reports(session, exam_id)
    if ExamStatus(exam.status) != ExamStatus.RELEASED:
        raise ConflictError(
            code="late_exam_open",
            message=f"Exam {exam.exam_code} is in {exam.status}: a late exam is on its way",
            ids=[exam.id],
        )
    _check_vetoes_done(session, exam)
    check_status_change(exam, new=ExamStatus.FINAL)
    names: list[str] = []
    for copy in report_copies(session, exam, vetoes=True):
        student = copy.result.student
        assert student is not None  # the check before grading wants every copy matched
        names.append(
            report_file_name(
                last_name=student.last_name,
                first_name=student.first_name,
                exam_code=exam.exam_code,
                language=as_language(exam.language),
                taken=names,
                kind=KIND,
            )
        )
        session.add(
            instance=Report(
                submission_id=copy.total.copy_id,
                kind=KIND,
                token=secrets.token_hex(nbytes=12),
                file_name=names[-1],
            )
        )
    audit.record(session, entity=exam, action="finished", payload={"reports": len(names)})
    set_status(session, exam, new=ExamStatus.FINAL)  # commits
    session.expire_all()  # the copies know their new reports now
    remove_folder(data_dir.final_reports(exam.exam_code))  # what an earlier finish left behind
    _make_missing(session, data_dir, exam, reports_of(session, exam_id))


def _check_vetoes_done(session: Session, exam: Exam) -> None:
    items: list[VetoItem] = items_of(session, exam.id)
    done: set[tuple[int, int]] = regraded(session, {item.submission_id for item in items})
    if left := [i.id for i in items if (i.submission_id, i.exercise_id) not in done]:
        raise ConflictError(
            code="vetoes_open", message="Some contested answers aren't graded again yet", ids=left
        )
    if left := [item.id for item in items if item.compared_at is None]:
        raise ConflictError(
            code="vetoes_not_compared",
            message="The new points of some contested answers don't count yet",
            ids=left,
        )


def reopen(session: Session, data_dir: DataDir, exam_id: int) -> None:
    """The exam is released again, e.g. for a contest file that came late, and its final reports
    are gone, sent or not. 409 `exam_not_final`. Commits."""
    exam: Exam = _final_exam(session, exam_id)
    check_status_change(exam, new=ExamStatus.RELEASED)
    reports: list[Report] = reports_of(session, exam_id)
    sent: list[JSONValue] = [r.submission_id for r in reports if r.sent_at is not None]
    for report in reports:
        session.delete(instance=report)
    audit.record(session, entity=exam, action="reopened", payload={"sent_to_copies": sent})
    set_status(session, exam, new=ExamStatus.RELEASED)  # commits
    session.expire_all()
    remove_folder(data_dir.final_reports(exam.exam_code))


# ---- The overview ------------------------------------------------------------------------------


@dataclass(frozen=True)
class FinalCopy:
    copy: ReportCopy
    answers: list[AnswerResult]
    """In the exam's order."""
    contested: bool
    report: Report


def overview(session: Session, exam_id: int) -> list[FinalCopy]:
    """Every copy's final result, by copy number; none before the exam is finished: names and
    points would show while contested answers are graded again."""
    exam: Exam = get_exam(session, exam_id)
    reports: dict[int, Report] = {r.submission_id: r for r in reports_of(session, exam_id)}
    if not reports:
        return []
    contested: set[int] = {item.submission_id for item in items_of(session, exam_id)}
    by_exercise: dict[int, list[AnswerResult]] = answers_by_exercise(session, exam)
    by_copy: dict[int, list[AnswerResult]] = {}
    for form in exam.forms:
        for exercise in form.exercises:
            for result in by_exercise.get(exercise.id, []):
                by_copy.setdefault(result.answer.sheet.submission_id, []).append(result)
    return [
        FinalCopy(
            copy=copy,
            answers=by_copy[copy.total.copy_id],
            contested=copy.total.copy_id in contested,
            report=reports[copy.total.copy_id],
        )
        for copy in report_copies(session, exam, vetoes=True)
    ]


# ---- The reports -------------------------------------------------------------------------------


def reports_of(session: Session, exam_id: int) -> list[Report]:
    """The final reports; none before the exam is finished."""
    return list(
        session.scalars(
            select(Report)
            .join(Submission)
            .where(Submission.exam_id == exam_id, Report.kind == KIND)
            .order_by(Report.file_name)
        )
    )


def set_sent(session: Session, copy_id: int, sent: bool) -> Exam:
    """The teacher ticks a final report off as sent, or takes that back. 404 without one; 409
    `exam_not_final`. Commits."""
    report: Report = _report_of(session, copy_id)
    exam: Exam = _final_exam(session, report.submission.exam_id)
    _tick(session, [report], sent)
    return exam


def set_contested_sent(session: Session, exam_id: int, sent: bool) -> None:
    """`set_sent` for everyone who contested something. 409 `exam_not_final`. Commits."""
    _final_exam(session, exam_id)
    contested: set[int] = {item.submission_id for item in items_of(session, exam_id)}
    _tick(session, [r for r in reports_of(session, exam_id) if r.submission_id in contested], sent)


def _tick(session: Session, reports: Sequence[Report], sent: bool) -> None:
    """Those ticked already keep the time they were sent."""
    for report in reports:
        if sent != (report.sent_at is not None):
            report.sent_at = utc_now() if sent else None
            audit.record(session, entity=report, action="sent" if sent else "sent_taken_back")
    session.commit()


def report_file(session: Session, data_dir: DataDir, copy_id: int) -> ReportFile:
    """404 before the exam is finished."""
    report: Report = _report_of(session, copy_id)
    exam: Exam = get_exam(session, report.submission.exam_id)
    return _files(session, data_dir, exam, [report])[0]


def all_files(session: Session, data_dir: DataDir, exam_id: int) -> ReportFile:
    """All final reports in one zip. 409 `exam_not_final`."""
    exam: Exam = get_exam(session, exam_id)
    reports: list[Report] = reports_of(session, exam_id)
    if not reports:
        raise _not_final(exam)
    return zipped(exam, _files(session, data_dir, exam, reports))


def _files(
    session: Session, data_dir: DataDir, exam: Exam, reports: Sequence[Report]
) -> list[ReportFile]:
    _make_missing(session, data_dir, exam, reports)
    folder: Path = data_dir.final_reports(exam.exam_code)
    return [ReportFile(r.file_name, content=(folder / r.file_name).read_bytes()) for r in reports]


def _make_missing(
    session: Session, data_dir: DataDir, exam: Exam, reports: Sequence[Report]
) -> None:
    folder: Path = data_dir.final_reports(exam.exam_code)
    missing: dict[int, str] = {
        r.submission_id: r.file_name for r in reports if not (folder / r.file_name).is_file()
    }
    if missing:
        for copy_id, html in make_final_reports(session, data_dir, exam, missing.keys()):
            write_atomic(folder / missing[copy_id], data=html.encode())


def _report_of(session: Session, copy_id: int) -> Report:
    report: Report | None = session.scalar(
        select(Report).where(Report.submission_id == copy_id, Report.kind == KIND)
    )
    if report is None:
        raise NotFoundError(what="final report", id=copy_id)
    return report


def _final_exam(session: Session, exam_id: int) -> Exam:
    exam: Exam = get_exam(session, exam_id)
    check_course_active(session, exam)
    if ExamStatus(exam.status) != ExamStatus.FINAL:
        raise _not_final(exam)
    return exam


def _not_final(exam: Exam) -> ConflictError:
    return ConflictError(
        code="exam_not_final", message=f"Exam {exam.exam_code} isn't finished", ids=[exam.id]
    )
