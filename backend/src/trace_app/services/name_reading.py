"""The name reader at work in the Students step (spec §4.4): it reads each copy's name box on
this computer, in the background, and fills in the students it's sure of; for the other copies
the Students step suggests a student. Names never go to the AI.

A job reads the copies whose name box hasn't been read yet, or has changed since (another page,
a turn, a moved box), then fills in the sure matches of the copies it read. A copy the teacher
gave a student, or took one from, is never changed: each picture is offered once.
"""

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.engine import end_transaction
from trace_app.db.models.absence import Absence
from trace_app.db.models.exam import Exam
from trace_app.db.models.job import Job
from trace_app.db.models.name_reading import NameReading
from trace_app.db.models.scan import Submission
from trace_app.domain import name_matching
from trace_app.domain.jobs import FINISHED, JobStatus
from trace_app.domain.json import JSONValue
from trace_app.domain.name_matching import Suggestion
from trace_app.ingestion import name_reader
from trace_app.ingestion.name_box import inside_frame
from trace_app.ingestion.name_reader import NameReader, ReaderUnavailableError
from trace_app.ingestion.pdf import RENDER_DPI
from trace_app.services import audit
from trace_app.services.errors import ConflictError
from trace_app.services.exams import get_exam
from trace_app.services.jobs import create_job
from trace_app.services.matching import (
    NAME_MARGIN,
    Matching,
    NameBox,
    copy_name_box,
    cut_name_box,
    get_matching,
)
from trace_app.services.scans import check_scans_open
from trace_app.storage.data_dir import DataDir

logger: logging.Logger = logging.getLogger(name=__name__)

READ_JOB: Final[str] = "read_names"
_METHOD: Final[str] = f"{name_reader.REVISION[:8]}-frame-1"
"""Part of every reading's version: another model or way of cutting reads again."""

type ReaderFactory = Callable[[DataDir], NameReader]


def model_folder(data_dir: DataDir) -> Path:
    return data_dir.name_reader(name_reader.REVISION)


def default_reader(data_dir: DataDir) -> NameReader:
    """The TrOCR reader, downloaded first if it isn't yet (ReaderUnavailableError if that
    fails)."""
    folder = model_folder(data_dir)
    if not name_reader.installed(folder):
        logger.info("Downloading the name reader (%d MB)", name_reader.DOWNLOAD_SIZE // 10**6)
        name_reader.download(folder)
    return name_reader.trocr_reader(folder)


class ReaderState(StrEnum):
    OFF = "off"
    """Turned off in TRACE's settings: students are picked by hand."""
    IDLE = "idle"
    WAITING = "waiting"
    DOWNLOADING = "downloading"
    """Reading, but first downloading the model (once)."""
    READING = "reading"
    FAILED = "failed"


@dataclass(frozen=True)
class ReaderStatus:
    state: ReaderState
    done: int = 0
    total: int = 0
    error: str | None = None


@dataclass(frozen=True)
class Reading:
    """What the reader made of one copy's name, as the Students step shows it."""

    read_as: str
    """Its best guess, without the stray marks it reads around a name."""
    suggestion: Suggestion | None
    """For a copy without a student: who it is, probably."""


def _version(name: NameBox) -> str:
    return f"{name.version}-{_METHOD}"


def _open(session: Session, exam: Exam) -> bool:
    try:
        check_scans_open(session, exam)
    except ConflictError:
        return False
    return True


def to_read(session: Session, exam_id: int) -> list[int]:
    """The copies whose name box isn't read in its current picture, in the strip's order."""
    matching: Matching = get_matching(session, exam_id)
    versions: dict[int, str] = _read_versions(session, [c.copy.id for c in matching.copies])
    return [
        c.copy.id
        for c in matching.copies
        if c.name is not None and versions.get(c.copy.id) != _version(c.name)
    ]


def _read_versions(session: Session, copy_ids: Sequence[int]) -> dict[int, str]:
    return {
        r.submission_id: r.version
        for r in session.scalars(select(NameReading).where(NameReading.submission_id.in_(copy_ids)))
    }


def _jobs(session: Session, exam_id: int) -> Sequence[Job]:
    return session.scalars(
        select(Job).where(Job.exam_id == exam_id, Job.type == READ_JOB).order_by(Job.id.desc())
    ).all()


def start(session: Session, exam_id: int, retry: bool = False) -> Job | None:
    """A job that reads what isn't read yet, unless one is on its way or nothing is to read.
    After a failed one (no internet for the download) only on `retry`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    if not _open(session, exam):
        return None
    jobs: Sequence[Job] = _jobs(session, exam_id)
    if jobs and JobStatus(jobs[0].status) not in FINISHED:
        return jobs[0]
    if jobs and jobs[0].status == JobStatus.FAILED and not retry:
        return None
    if not to_read(session, exam_id):
        return None
    job: Job = create_job(session, type=READ_JOB, payload={}, exam_id=exam_id)
    session.commit()
    return job


def status(session: Session, data_dir: DataDir, exam_id: int, enabled: bool) -> ReaderStatus:
    if not enabled:
        return ReaderStatus(state=ReaderState.OFF)
    jobs: Sequence[Job] = _jobs(session, exam_id)
    if not jobs:
        return ReaderStatus(state=ReaderState.IDLE)
    job: Job = jobs[0]
    match JobStatus(job.status):
        case JobStatus.QUEUED | JobStatus.SCHEDULED:
            return ReaderStatus(state=ReaderState.WAITING, total=job.total or 0)
        case JobStatus.RUNNING | JobStatus.PAUSING | JobStatus.CANCELLING:
            downloading: bool = not name_reader.installed(model_folder(data_dir))
            return ReaderStatus(
                state=ReaderState.DOWNLOADING if downloading else ReaderState.READING,
                done=job.done,
                total=job.total or 0,
            )
        case JobStatus.FAILED:
            return ReaderStatus(state=ReaderState.FAILED, error=job.error)
        case _:
            return ReaderStatus(state=ReaderState.IDLE)


def read_copy(
    sessions: sessionmaker[Session], data_dir: DataDir, reader: ReaderFactory, copy_id: int
) -> None:
    """Reads one copy's name box, unless it's read in its current picture already (or the
    copy is gone). A picture that can't be read is stored without guesses: not read again.
    ReaderUnavailableError if the model can't be downloaded: the job fails, to retry."""
    with sessions() as session:
        copy: Submission | None = session.get(entity=Submission, ident=copy_id)
        if copy is None:
            return
        name: NameBox | None = copy_name_box(session, get_exam(session, copy.exam_id), copy)
        if name is None:
            return
        version: str = _version(name)
        reading: NameReading | None = session.scalar(
            select(NameReading).where(NameReading.submission_id == copy_id)
        )
        if reading is not None and reading.version == version:
            return
        # Reading takes a moment, the first time also the model's download: others may
        # write meanwhile, so the reading is stored against the copy as it is then.
        end_transaction(session)
        picture: Image.Image | None = cut_name_box(data_dir, name)
        guesses: list[str] = []
        if picture is not None:
            loaded: NameReader = reader(data_dir)
            try:
                guesses = loaded.read(inside_frame(picture, RENDER_DPI, NAME_MARGIN))
            except ReaderUnavailableError:
                raise
            except Exception:  # one odd picture must not stop the others: picked by hand
                logger.exception("Copy %d: its name couldn't be read", copy_id)
        reading = session.scalar(
            select(NameReading)
            .where(NameReading.submission_id == copy_id)
            .execution_options(populate_existing=True)
        )
        if reading is None:
            session.add(
                instance=NameReading(submission_id=copy_id, version=version, guesses=guesses)
            )
        else:
            reading.version, reading.guesses, reading.offered = version, guesses, False
        try:
            session.commit()
        except IntegrityError:  # the copy was deleted meanwhile (a new split)
            session.rollback()


def fill_sure(session: Session, exam_id: int) -> int:
    """The copies read in a new picture (not offered yet) that have no student get their
    sure match; each picture is offered once, so a student the teacher took away stays away
    until the picture changes. Returns how many. Commits."""
    exam: Exam = get_exam(session, exam_id)
    if not _open(session, exam):
        return 0
    matching: Matching = get_matching(session, exam_id)
    readings: dict[int, NameReading] = _current(session, matching)
    filled: list[JSONValue] = []
    for copy_id, suggestion in _suggestions(session, matching, readings).items():
        if not suggestion.sure or readings[copy_id].offered:
            continue
        # Only if the copy still has no student: the teacher may have picked one meanwhile.
        done = session.execute(
            update(Submission)
            .where(Submission.id == copy_id, Submission.student_id.is_(None))
            .values(student_id=suggestion.student_id, student_by_reader=True)
        )
        if getattr(done, "rowcount", 0):
            filled.append({"copy": copy_id, "student": suggestion.student_id})
    for reading in readings.values():
        reading.offered = True
    if filled:
        audit.record(session, entity=exam, action="names_read", payload={"filled": filled})
    try:
        session.commit()
    except IntegrityError:  # the teacher gave one of these students another copy meanwhile
        session.rollback()
        return 0
    return len(filled)


def _current(session: Session, matching: Matching) -> dict[int, NameReading]:
    """The readings of the copies' current pictures."""
    versions: dict[int, str] = {
        c.copy.id: _version(c.name) for c in matching.copies if c.name is not None
    }
    return {
        r.submission_id: r
        for r in session.scalars(select(NameReading).where(NameReading.submission_id.in_(versions)))
        if r.version == versions[r.submission_id]
    }


def _suggestions(
    session: Session, matching: Matching, readings: Mapping[int, NameReading]
) -> dict[int, Suggestion]:
    """A student for each copy without one, among the students of the class who have no copy,
    aren't marked absent (or write the exam later) and haven't left."""
    absent: set[int] = set(
        session.scalars(
            select(Absence.student_id).where(
                Absence.exam_id == matching.exam.id, Absence.late_form_id.is_(None)
            )
        )
    )
    free: list[name_matching.Student] = [
        name_matching.Student(
            id=s.student.id, first_name=s.student.first_name, last_name=s.student.last_name
        )
        for s in matching.students
        if s.copy_id is None and s.student.id not in absent and s.student.left_at is None
    ]
    open_copies: dict[int, list[str]] = {
        c.copy.id: readings[c.copy.id].guesses
        for c in matching.copies
        if c.copy.student_id is None and c.copy.id in readings
    }
    return name_matching.suggest(open_copies, free)


def readings(session: Session, matching: Matching) -> dict[int, Reading]:
    """What was read on each copy whose current picture is read, with a suggestion for those
    without a student."""
    current: dict[int, NameReading] = _current(session, matching)
    suggestions: dict[int, Suggestion] = _suggestions(session, matching, current)
    return {
        copy_id: Reading(read_as=_clean(reading.guesses), suggestion=suggestions.get(copy_id))
        for copy_id, reading in current.items()
    }


def _clean(guesses: Sequence[str]) -> str:
    """The best guess as the teacher sees it: without the runs of ____ or 000, the stray
    number and dots the reader adds after a name (names have no digits)."""
    if not guesses:
        return ""
    first: str = str(re.split(r"_{3,}|(?:\s0{3})+", guesses[0])[0])
    return re.sub(r"(?:\s+\d+)+\W*$", "", first).strip(" .,:;-_'\"")
