"""What the first reports (services/release.py) and the final ones (services/final.py) share: their
rows and their files.

The database says what is in a report; its file is made from that. So a missing file (deleted by
hand, or the computer stopped meanwhile) is simply made again when it's needed.
"""

import io
import secrets
import zipfile
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.exam import Exam
from trace_app.db.models.report import Report
from trace_app.db.models.scan import Submission
from trace_app.domain.exam_settings import as_language
from trace_app.domain.report_files import ReportKind, report_file_name
from trace_app.services import audit
from trace_app.services.errors import NotFoundError
from trace_app.services.reports import ReportCopy
from trace_app.storage.files import write_atomic


@dataclass(frozen=True)
class ReportFile:
    name: str
    content: bytes


def reports_of_kind(session: Session, exam_id: int, kind: ReportKind) -> list[Report]:
    """The exam's reports, by file name."""
    return list(
        session.scalars(
            select(Report)
            .join(Submission)
            .where(Submission.exam_id == exam_id, Report.kind == kind)
            .order_by(Report.file_name)
        )
    )


def find_report(session: Session, copy_id: int, kind: ReportKind) -> Report | None:
    return session.scalar(
        select(Report).where(Report.submission_id == copy_id, Report.kind == kind)
    )


def report_of_copy(session: Session, copy_id: int, kind: ReportKind) -> Report:
    report: Report | None = find_report(session, copy_id, kind)
    if report is None:
        raise NotFoundError(what=f"{kind} report", id=copy_id)
    return report


def new_reports(
    exam: Exam, copies: Iterable[ReportCopy], kind: ReportKind, taken: Collection[str] = ()
) -> list[Report]:
    """A report per copy, with its file name (`taken`: the names in use) and token; the caller
    adds them to the session."""
    names: list[str] = list(taken)
    reports: list[Report] = []
    for copy in copies:
        student = copy.result.student
        assert student is not None  # the check before grading wants every copy matched
        names.append(
            report_file_name(
                last_name=student.last_name,
                first_name=student.first_name,
                exam_code=exam.exam_code,
                language=as_language(exam.language),
                taken=names,
                kind=kind,
            )
        )
        reports.append(
            Report(
                submission_id=copy.total.copy_id,
                kind=kind,
                token=secrets.token_hex(nbytes=12),
                file_name=names[-1],
            )
        )
    return reports


def tick(session: Session, report: Report, sent: bool) -> bool:
    """Whether the tick changed: a report ticked already keeps the time it was sent."""
    if sent == (report.sent_at is not None):
        return False
    report.sent_at = utc_now() if sent else None
    audit.record(session, entity=report, action="sent" if sent else "sent_taken_back")
    return True


# ---- Files -------------------------------------------------------------------------------------


def missing_files(folder: Path, reports: Sequence[Report]) -> dict[int, Report]:
    """By copy id."""
    return {r.submission_id: r for r in reports if not (folder / r.file_name).is_file()}


def write_files(folder: Path, reports: dict[int, Report], made: Iterable[tuple[int, str]]) -> None:
    """`made`: the HTML by copy id."""
    names: dict[int, str] = {copy_id: r.file_name for copy_id, r in reports.items()}
    for copy_id, html in made:
        write_atomic(folder / names[copy_id], data=html.encode())


def read_files(folder: Path, reports: Sequence[Report]) -> list[ReportFile]:
    return [ReportFile(r.file_name, content=(folder / r.file_name).read_bytes()) for r in reports]


def zipped(exam: Exam, files: Sequence[ReportFile]) -> ReportFile:
    """Named after the exam, with the suffix the files have."""
    out = io.BytesIO()
    with zipfile.ZipFile(file=out, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            archive.writestr(file.name, data=file.content)
    suffix: str = Path(files[0].name).stem.rsplit("_", maxsplit=1)[-1]
    return ReportFile(name=f"{exam.exam_code}_{suffix}.zip", content=out.getvalue())
