"""Finishing an exam (spec §4.9): once every contested answer is graded again and compared, the
results are final. Every student gets a final report: without the form to contest, and with what
was graded again. Everything is read-only then, except for ticking off which of these reports
were sent; the teacher can open the exam again, which deletes them.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exam
from trace_app.db.models.report import Report
from trace_app.db.models.veto import VetoItem
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.json import JSONValue
from trace_app.domain.report_files import ReportKind
from trace_app.services import audit
from trace_app.services.errors import ConflictError
from trace_app.services.exams import check_course_active, check_status_change, get_exam, set_status
from trace_app.services.grading_results import AnswerResult, answers_by_exercise
from trace_app.services.release import exam_with_reports
from trace_app.services.report_store import (
    ReportFile,
    missing_files,
    new_reports,
    read_files,
    report_of_copy,
    reports_of_kind,
    tick,
    write_files,
    zipped,
)
from trace_app.services.reports import ReportCopy, make_final_reports, report_copies
from trace_app.services.veto_items import check_all_regraded, items_of
from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import remove_folder

KIND: Final[ReportKind] = "final"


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
    new: list[Report] = new_reports(exam, report_copies(session, exam, vetoes=True), KIND)
    session.add_all(new)
    audit.record(session, entity=exam, action="finished", payload={"reports": len(new)})
    set_status(session, exam, new=ExamStatus.FINAL)  # commits
    session.expire_all()  # the copies know their new reports now
    remove_folder(data_dir.final_reports(exam.exam_code))  # what an earlier finish left behind
    _make_missing(session, data_dir, exam, reports_of(session, exam_id))


def _check_vetoes_done(session: Session, exam: Exam) -> None:
    items: list[VetoItem] = items_of(session, exam.id)
    check_all_regraded(session, items)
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
    return reports_of_kind(session, exam_id, KIND)


def set_sent(session: Session, copy_id: int, sent: bool) -> Exam:
    """The teacher ticks a final report off as sent, or takes that back. 404 without one; 409
    `exam_not_final`. Commits."""
    report: Report = report_of_copy(session, copy_id, KIND)
    exam: Exam = _final_exam(session, report.submission.exam_id)
    _tick(session, [report], sent)
    return exam


def set_contested_sent(session: Session, exam_id: int, sent: bool) -> None:
    """`set_sent` for everyone who contested something. 409 `exam_not_final`. Commits."""
    _final_exam(session, exam_id)
    contested: set[int] = {item.submission_id for item in items_of(session, exam_id)}
    _tick(session, [r for r in reports_of(session, exam_id) if r.submission_id in contested], sent)


def _tick(session: Session, reports: Sequence[Report], sent: bool) -> None:
    for report in reports:
        tick(session, report, sent)
    session.commit()


def report_file(session: Session, data_dir: DataDir, copy_id: int) -> ReportFile:
    """404 before the exam is finished."""
    report: Report = report_of_copy(session, copy_id, KIND)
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
    return read_files(folder, reports)


def _make_missing(
    session: Session, data_dir: DataDir, exam: Exam, reports: Sequence[Report]
) -> None:
    folder: Path = data_dir.final_reports(exam.exam_code)
    if missing := missing_files(folder, reports):
        write_files(folder, missing, make_final_reports(session, data_dir, exam, missing.keys()))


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
