"""Releasing an exam (spec §4.7): once the review is done, every student gets their report, with a
token and, if the teacher knows it already, a deadline for contesting. The teacher sends the
files by hand and ticks them off. A late exam after that is a release of its own: only the new
reports are made, everything else stays (services/released.py).

The database says what is in a report; its file is made from that. Results can't change any
more after the release, so a missing file (deleted by hand, or the computer stopped meanwhile)
is simply made again when it's needed.
"""

import io
import secrets
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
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
from trace_app.domain.report_files import report_file_name
from trace_app.reports.render import Contest
from trace_app.services import audit, cohort
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import (
    check_course_active,
    check_not_final,
    check_status_change,
    get_exam,
    set_status,
)
from trace_app.services.grading_results import answers_by_exercise
from trace_app.services.jobs import grading_jobs
from trace_app.services.reports import hand_in_of, make_reports, report_copies
from trace_app.services.review import check_in_review, review_entries
from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import remove_folder, write_atomic

KIND: Final = "provisional"


# ---- Whether the review is done ----------------------------------------------------------------


@dataclass(frozen=True)
class ReviewGaps:
    """What the review still needs before the reports can go out (spec §4.6)."""

    answers: int
    """Of the review set, not checked yet."""
    observations: int
    """Of the AI, not marked as seen yet."""
    out_of_date: int
    """Answers without points that count, and exercises to compare again."""
    grading: int
    """Jobs still on their way (also paused): their grades would come after the release."""

    @property
    def none(self) -> bool:
        return not (self.answers or self.observations or self.out_of_date or self.grading)


def review_gaps(session: Session, exam: Exam) -> ReviewGaps:
    cohorts = cohort.states(session, exam).values()
    return ReviewGaps(
        answers=sum(entry.state == "open" for entry in review_entries(session, exam.id)),
        observations=sum(
            observation.acknowledged_at is None
            for found in cohorts
            for observation in cohort.current_observations(found)
        ),
        out_of_date=sum(
            result.counting_points is None
            for results in answers_by_exercise(session, exam).values()
            for result in results
        )
        + sum(found.state in cohort.OPEN for found in cohorts),
        grading=len(grading_jobs(session, exam.id)),
    )


def review_done(session: Session, exam: Exam) -> bool:
    """Every answer of the review set is checked, every observation seen, nothing out of date;
    also once the exam is released."""
    match ExamStatus(exam.status):
        case ExamStatus.RELEASED | ExamStatus.FINAL:
            return True
        case ExamStatus.REVIEW:
            return review_gaps(session, exam).none
        case _:
            return False


# ---- The release -------------------------------------------------------------------------------


def reports_of(session: Session, exam_id: int) -> list[Report]:
    """The exam's reports; none before the release."""
    return list(
        session.scalars(
            select(Report)
            .join(Submission)
            .where(Submission.exam_id == exam_id, Report.kind == KIND)
            .order_by(Report.file_name)
        )
    )


def release(session: Session, data_dir: DataDir, exam_id: int, deadline: date | None) -> None:
    """The results are fixed from now on, and every student's report is made; for a late exam
    after the release only the new ones, with a deadline of their own. 409 `review_not_done`, and
    those of `check_in_review`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    check_in_review(session, exam)
    if not review_gaps(session, exam).none:
        raise ConflictError(
            code="review_not_done",
            message=f"The review of exam {exam.exam_code} isn't done yet",
            ids=[exam.id],
        )
    before: list[Report] = reports_of(session, exam_id)
    number: int = max((report.release for report in before), default=0) + 1
    done: set[int] = {report.submission_id for report in before}
    names: list[str] = [report.file_name for report in before]
    for copy in report_copies(session, exam):
        if copy.total.copy_id in done:
            continue
        student = copy.result.student
        assert student is not None  # the check before grading wants every copy matched
        names.append(
            report_file_name(
                last_name=student.last_name,
                first_name=student.first_name,
                exam_code=exam.exam_code,
                language=as_language(exam.language),
                taken=names,
            )
        )
        session.add(
            instance=Report(
                submission_id=copy.total.copy_id,
                kind=KIND,
                token=secrets.token_hex(nbytes=12),
                file_name=names[-1],
                deadline=deadline,
                file_deadline=deadline,
                release=number,
            )
        )
    audit.record(
        session,
        entity=exam,
        action="released",
        payload={
            "release": number,
            "reports": len(names) - len(before),
            "deadline": _iso(deadline),
        },
    )
    set_status(session, exam, new=ExamStatus.RELEASED)  # commits
    session.expire_all()  # the copies know their reports now
    _make_missing(session, data_dir, exam, reports_of(session, exam_id))


def take_back(session: Session, data_dir: DataDir, exam_id: int) -> None:
    """The exam is in the review again and the reports of its last release are gone (a late
    exam's: the class keeps its own). 409 `reports_sent` once one of them is ticked as sent,
    `copies_contested`, `exam_not_released`. Commits."""
    exam: Exam = exam_with_reports(session, exam_id)
    if ExamStatus(exam.status) != ExamStatus.RELEASED:
        raise _not_released(exam)  # a late exam is on its way: the class keeps its reports
    every: list[Report] = reports_of(session, exam_id)
    last: int = max(report.release for report in every)
    reports: list[Report] = [report for report in every if report.release == last]
    if sent := [r.submission_id for r in reports if r.sent_at is not None]:
        raise ConflictError(
            code="reports_sent",
            message="Some students have their report already",
            ids=sent,
        )
    _check_not_contested(session, reports)
    check_status_change(exam, new=ExamStatus.REVIEW)
    folder: Path = data_dir.provisional_reports(exam.exam_code)
    files: list[Path] = [folder / report.file_name for report in reports]
    for report in reports:
        session.delete(instance=report)
    audit.record(session, entity=exam, action="release_taken_back", payload={"release": last})
    set_status(session, exam, new=ExamStatus.REVIEW)  # commits
    session.expire_all()  # the copies can change again
    if len(reports) == len(every):
        remove_folder(folder)
    for file in files:
        file.unlink(missing_ok=True)


def _check_not_contested(session: Session, reports: Sequence[Report]) -> None:
    """A student who contests something has their report, ticked as sent or not."""
    contested: list[int] = sorted(
        set(
            session.scalars(
                select(VetoItem.submission_id).where(
                    VetoItem.submission_id.in_([r.submission_id for r in reports])
                )
            )
        )
    )
    if contested:
        raise ConflictError(
            code="copies_contested",
            message="Some students contest exercises of these reports already",
            ids=contested,
        )


def set_deadline(
    session: Session, data_dir: DataDir, exam_id: int, number: int, deadline: date | None
) -> None:
    """Sets, changes or removes a release's deadline. Its reports not sent yet say it from now
    on; those sent keep their file. 404 without this release; 409 `exam_not_released`. Commits."""
    exam: Exam = exam_with_reports(session, exam_id)
    reports: list[Report] = [r for r in reports_of(session, exam_id) if r.release == number]
    if not reports:
        raise NotFoundError(what="release", id=number)
    before: date | None = reports[0].deadline
    if deadline == before:
        return
    for report in reports:
        report.deadline = deadline
        if report.sent_at is None:
            _set_file_deadline(data_dir, exam, report)
    audit.record(
        session,
        entity=exam,
        action="deadline_changed",
        payload={"release": number, "from": _iso(before), "to": _iso(deadline)},
    )
    session.commit()
    _make_missing(session, data_dir, exam, reports)


def set_sent(session: Session, data_dir: DataDir, copy_id: int, sent: bool) -> Exam:
    """The teacher ticks a report off as sent, or takes the tick back (then it gets the deadline
    as it is now). 404 without a report; 409 `exam_not_released`. Commits."""
    report: Report = _report_of(session, copy_id)
    exam: Exam = exam_with_reports(session, report.submission.exam_id)
    _tick(session, data_dir, exam, [report], sent)
    return exam


def set_all_sent(session: Session, data_dir: DataDir, exam_id: int, sent: bool) -> None:
    """`set_sent` for every report of the exam. 409 `exam_not_released`. Commits."""
    exam: Exam = exam_with_reports(session, exam_id)
    _tick(session, data_dir, exam, reports_of(session, exam_id), sent)


def _tick(
    session: Session, data_dir: DataDir, exam: Exam, reports: Sequence[Report], sent: bool
) -> None:
    """Those ticked already keep the time they were sent."""
    for report in reports:
        if sent == (report.sent_at is not None):
            continue
        report.sent_at = utc_now() if sent else None
        if not sent and report.file_deadline != report.deadline:
            _set_file_deadline(data_dir, exam, report)
        audit.record(session, entity=report, action="sent" if sent else "sent_taken_back")
    session.commit()


# ---- The files ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReportFile:
    name: str
    content: bytes


def report_file(session: Session, data_dir: DataDir, copy_id: int) -> ReportFile | None:
    """A copy's report as the student gets it; None before its release."""
    report: Report | None = _find_report(session, copy_id)
    if report is None:
        return None
    exam: Exam = get_exam(session, report.submission.exam_id)
    return _files(session, data_dir, exam, [report])[0]


def all_files(session: Session, data_dir: DataDir, exam_id: int) -> ReportFile:
    """All reports of the exam in one zip. 409 `exam_not_released`."""
    exam: Exam = get_exam(session, exam_id)
    reports: list[Report] = reports_of(session, exam_id)
    if not reports:
        raise _not_released(exam)
    return zipped(exam, _files(session, data_dir, exam, reports))


def zipped(exam: Exam, files: Sequence[ReportFile]) -> ReportFile:
    """Named after the exam, with the suffix the files have."""
    out = io.BytesIO()
    with zipfile.ZipFile(file=out, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            archive.writestr(file.name, data=file.content)
    suffix: str = Path(files[0].name).stem.rsplit("_", maxsplit=1)[-1]
    return ReportFile(name=f"{exam.exam_code}_{suffix}.zip", content=out.getvalue())


def _files(
    session: Session, data_dir: DataDir, exam: Exam, reports: Sequence[Report]
) -> list[ReportFile]:
    _make_missing(session, data_dir, exam, reports)
    folder: Path = data_dir.provisional_reports(exam.exam_code)
    return [ReportFile(r.file_name, content=(folder / r.file_name).read_bytes()) for r in reports]


def _make_missing(
    session: Session, data_dir: DataDir, exam: Exam, reports: Sequence[Report]
) -> None:
    folder: Path = data_dir.provisional_reports(exam.exam_code)
    missing: dict[int, Report] = {
        r.submission_id: r for r in reports if not (folder / r.file_name).is_file()
    }
    if not missing:
        return
    contests: dict[int, Contest] = {
        copy_id: Contest(token=r.token, hand_in=hand_in_of(exam), deadline=r.file_deadline)
        for copy_id, r in missing.items()
    }
    for copy_id, html in make_reports(session, data_dir, exam, contests):
        write_atomic(folder / missing[copy_id].file_name, data=html.encode())


def _set_file_deadline(data_dir: DataDir, exam: Exam, report: Report) -> None:
    """The file goes first: if something stops here, it's missing and made again, never old."""
    folder: Path = data_dir.provisional_reports(exam.exam_code)
    (folder / report.file_name).unlink(missing_ok=True)
    report.file_deadline = report.deadline


def _find_report(session: Session, copy_id: int) -> Report | None:
    return session.scalar(
        select(Report).where(Report.submission_id == copy_id, Report.kind == KIND)
    )


def _report_of(session: Session, copy_id: int) -> Report:
    report: Report | None = _find_report(session, copy_id)
    if report is None:
        raise NotFoundError(what="report", id=copy_id)
    return report


def exam_with_reports(session: Session, exam_id: int) -> Exam:
    """409 `exam_not_released`, `exam_final`. Also while it's back in an earlier step for a late
    exam: the class's reports can be sent and contested meanwhile."""
    exam: Exam = get_exam(session, exam_id)
    check_course_active(session, exam)
    if not exam.released:
        raise _not_released(exam)
    check_not_final(exam)
    return exam


def _not_released(exam: Exam) -> ConflictError:
    return ConflictError(
        code="exam_not_released",
        message=f"The reports of exam {exam.exam_code} aren't out",
        ids=[exam.id],
    )


def _iso(day: date | None) -> str | None:
    return day.isoformat() if day is not None else None
