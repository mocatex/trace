"""The trash (spec §4.12): deleted exams and classes, until they're restored or deleted for good.

A class goes there with its students, courses and exams, as one entry. Exams deleted before
keep an entry of their own, which can only be restored once the class is back.

The database says what is in the trash; the files follow (storage/trash_files.py). If TRACE
stops in between, some files are still in their old place: restoring and deleting for good look
in both. Names and codes in the trash stay taken, so restoring never clashes.
"""

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session, joinedload

from trace_app.db.base import WITH_TRASH, Trashable, utc_now
from trace_app.db.models.course import Course
from trace_app.db.models.exam import Exam, ExamForm
from trace_app.db.models.exercise_import import ExerciseImport
from trace_app.db.models.scan import Submission
from trace_app.db.models.school_class import SchoolClass, Student
from trace_app.db.models.trash import TrashEntry
from trace_app.domain.jobs import JobStatus
from trace_app.domain.json import JSONObject
from trace_app.services import audit
from trace_app.services.batch import get_all
from trace_app.services.errors import ConflictError
from trace_app.services.exams import check_course_active
from trace_app.services.jobs import list_jobs
from trace_app.storage import trash_files
from trace_app.storage.data_dir import DataDir
from trace_app.storage.trash_files import ExamFiles

logger: logging.Logger = logging.getLogger(name=__name__)


@dataclass(frozen=True)
class TrashedExam:
    entry: TrashEntry
    exam: Exam
    copies: int
    class_entry_id: int | None
    """The class's own entry, if it's in the trash too: the exam can only be restored once the
    class is back, or together with it."""


@dataclass(frozen=True)
class TrashedClass:
    entry: TrashEntry
    school_class: SchoolClass
    students: int
    courses: int
    exams: int
    """Those that went along."""
    exams_before: int
    """Those deleted before, with an entry of their own: deleting the class for good deletes
    them too."""
    copies: int
    """Of all these exams."""


# ---- Reading ---------------------------------------------------------------------------------


def list_trash(session: Session) -> list[TrashedExam | TrashedClass]:
    """The latest deletion first."""
    entries: Sequence[TrashEntry] = session.scalars(
        select(TrashEntry).order_by(TrashEntry.id.desc())
    ).all()
    exams: list[Exam] = _exams(session, [entry.id for entry in entries])
    copies: dict[int, int] = _count_by(session, Submission.exam_id)
    classes: dict[int | None, SchoolClass] = {
        c.trash_id: c
        for c in session.scalars(
            select(SchoolClass).where(SchoolClass.trash_id.is_not(None)),
            execution_options=WITH_TRASH,
        )
    }
    students: dict[int, int] = _count_by(session, Student.class_id)
    courses: dict[int, int] = _count_by(session, Course.class_id)

    def of_exam(entry: TrashEntry) -> TrashedExam:
        exam: Exam = next(e for e in exams if e.trash_id == entry.id)
        return TrashedExam(entry, exam, copies.get(exam.id, 0), class_entry_id=exam.course.trash_id)

    def of_class(entry: TrashEntry) -> TrashedClass:
        found: SchoolClass = classes[entry.id]
        its: list[Exam] = [e for e in exams if e.course.class_id == found.id]
        along: int = sum(e.trash_id == entry.id for e in its)
        return TrashedClass(
            entry,
            found,
            students=students.get(found.id, 0),
            courses=courses.get(found.id, 0),
            exams=along,
            exams_before=len(its) - along,
            copies=sum(copies.get(e.id, 0) for e in its),
        )

    return [of_exam(e) if e.kind == "exam" else of_class(e) for e in entries]


def _count_by(session: Session, column: InstrumentedAttribute[int]) -> dict[int, int]:
    rows = session.execute(
        select(column, func.count()).group_by(column), execution_options=WITH_TRASH
    )
    return {row[0]: row[1] for row in rows}


def _exams(session: Session, entry_ids: Sequence[int]) -> list[Exam]:
    """The exams that went to the trash with these entries, with course and class."""
    return list(
        session.scalars(
            select(Exam)
            .where(Exam.trash_id.in_(entry_ids))
            .options(
                joinedload(Exam.course).joinedload(Course.school_class),
                joinedload(Exam.course).joinedload(Course.module),
            )
            .order_by(Exam.id),
            execution_options=WITH_TRASH,
        )
    )


# ---- Into the trash --------------------------------------------------------------------------


def trash_exams(session: Session, data_dir: DataDir, exam_ids: Sequence[int]) -> None:
    """All of them or none, each as an entry of its own. 409 `exam_busy` while one is being
    worked on; an exam of an archived class or module is read-only."""
    exams: list[Exam] = get_all(session, model=Exam, ids=exam_ids, what="exam")
    for exam in exams:
        check_course_active(session, exam)
    _stop_jobs(session, exams)
    moves: list[tuple[str, ExamFiles]] = []
    for exam in exams:
        entry: TrashEntry = _new_entry(session, data_dir, kind="exam", name=exam.exam_code)
        _put(session, entry, [exam])
        moves.append((entry.folder, _files(session, exam)))
    session.commit()
    _move_away(data_dir, moves)


def trash_classes(session: Session, data_dir: DataDir, class_ids: Sequence[int]) -> None:
    """All of them or none, archived ones too, each with its students, courses and exams.
    409 `exam_busy` while one of the exams is being worked on."""
    classes: list[SchoolClass] = get_all(session, model=SchoolClass, ids=class_ids, what="class")
    moves: list[tuple[str, ExamFiles]] = []
    for school_class in classes:
        courses: Sequence[Course] = session.scalars(
            select(Course).where(Course.class_id == school_class.id)
        ).all()
        exams: Sequence[Exam] = session.scalars(
            select(Exam).where(Exam.course_id.in_([c.id for c in courses]))
        ).all()
        _stop_jobs(session, exams)
        entry: TrashEntry = _new_entry(session, data_dir, kind="class", name=school_class.name)
        _put(session, entry, [school_class, *courses, *exams])
        moves.extend((entry.folder, _files(session, exam)) for exam in exams)
    session.commit()
    _move_away(data_dir, moves)


def _stop_jobs(session: Session, exams: Iterable[Exam]) -> None:
    """Scheduled and paused work ends (what it has done stays); work going on right now writes
    files, so it must finish first."""
    busy: list[int] = []
    for exam in exams:
        for job in list_jobs(session, exam.id, active=True):
            if job.status not in (JobStatus.SCHEDULED, JobStatus.PAUSED):
                busy.append(exam.id)
                continue
            job.status, job.finished_at = JobStatus.CANCELLED.value, utc_now()
            audit.record(session, entity=job, action="cancelled")
    if busy:
        session.rollback()
        raise ConflictError(
            code="exam_busy",
            message="TRACE is still working on this exam",
            ids=list(dict.fromkeys(busy)),
        )


def _new_entry(session: Session, data_dir: DataDir, kind: str, name: str) -> TrashEntry:
    now: datetime = utc_now()
    folder: str = trash_files.free_folder(
        data_dir,
        f"{now.astimezone():%Y-%m-%d}-{name}",
        taken=session.scalars(select(TrashEntry.folder)).all(),
    )
    entry = TrashEntry(kind=kind, folder=folder, created_at=now)
    session.add(entry)
    session.flush()
    return entry


def _put(session: Session, entry: TrashEntry, rows: Sequence[Exam | Course | SchoolClass]) -> None:
    """The first row is what was deleted; the others go along."""
    audit.record(session, entity=rows[0], action="trashed")
    for row in rows:
        row.trash_id = entry.id
    session.flush()


def _move_away(data_dir: DataDir, moves: Iterable[tuple[str, ExamFiles]]) -> None:
    for folder, files in moves:
        try:
            trash_files.to_trash(data_dir, folder, files)
        except OSError:  # e.g. a file open on Windows: it stays, and is found there later
            logger.exception("Some files of %s couldn't be moved to the trash", files.exam_code)


# ---- Out of the trash ------------------------------------------------------------------------


def restore(session: Session, data_dir: DataDir, entry_ids: Sequence[int]) -> None:
    """All of them or none. 409 `class_in_trash`: an exam's class must come back first (or
    together with it)."""
    entries: list[TrashEntry] = get_all(session, model=TrashEntry, ids=entry_ids, what="trash")
    ids: list[int] = [entry.id for entry in entries]
    exams: list[Exam] = _exams(session, ids)
    if homeless := [e.id for e in exams if e.course.trash_id not in (None, *ids)]:
        raise ConflictError(
            code="class_in_trash",
            message="The class of these exams is in the trash: restore it first",
            ids=homeless,
        )
    folders: dict[int | None, str] = {entry.id: entry.folder for entry in entries}
    for exam in exams:  # the files first: if this fails, the entries are still there
        trash_files.from_trash(data_dir, folders[exam.trash_id], _files(session, exam))
    rows: list[Exam | Course | SchoolClass] = [
        *exams,
        *_trashed(session, Course, ids),
        *_trashed(session, SchoolClass, ids),
    ]
    for row in rows:
        if isinstance(row, SchoolClass) or (
            isinstance(row, Exam) and row.course.trash_id != row.trash_id
        ):
            audit.record(session, entity=row, action="restored")
    for row in rows:
        row.trash_id = None
    session.flush()
    for entry in entries:
        session.delete(entry)
    session.commit()
    for folder in folders.values():
        trash_files.delete_folder(data_dir, folder)


def delete_for_good(session: Session, data_dir: DataDir, entry_ids: Sequence[int]) -> None:
    """All of them or none: the files and every row, the history included (a deleted exam
    leaves one line in its class's). A class takes the exams along that were deleted before it.
    Nothing can bring them back."""
    entries: dict[int, TrashEntry] = {
        entry.id: entry for entry in get_all(session, model=TrashEntry, ids=entry_ids, what="trash")
    }
    classes: list[SchoolClass] = _trashed(session, SchoolClass, list(entries))
    class_ids: set[int] = {c.id for c in classes}
    everything: Sequence[TrashEntry] = session.scalars(select(TrashEntry)).all()
    exams: list[Exam] = [
        e
        for e in _exams(session, [entry.id for entry in everything])
        if e.trash_id in entries or e.course.class_id in class_ids
    ]
    its: set[int | None] = {e.trash_id for e in exams}
    entries |= {entry.id: entry for entry in everything if entry.id in its}

    # The files first: if TRACE stops here, the entries are still there to try again.
    for exam in exams:
        trash_files.delete(data_dir, _files(session, exam))
    for entry in entries.values():
        trash_files.delete_folder(data_dir, entry.folder)
    for exam in exams:
        session.delete(exam)
        if exam.course.class_id not in class_ids:  # one line stays in its class's history
            payload: JSONObject = {"title": exam.title, "code": exam.exam_code}
            session.flush()
            audit.record(session, entity=exam, action="deleted", payload=payload)
    session.flush()
    for school_class in classes:
        session.delete(school_class)
    session.flush()  # nothing refers to the entries any more
    for entry in entries.values():
        session.delete(entry)
    session.commit()


def _trashed[M: Trashable](session: Session, model: type[M], entry_ids: Sequence[int]) -> list[M]:
    return list(
        session.scalars(
            select(model).where(model.trash_id.in_(entry_ids)), execution_options=WITH_TRASH
        )
    )


def _files(session: Session, exam: Exam) -> ExamFiles:
    imports: Sequence[int] = session.scalars(
        select(ExerciseImport.id)
        .join(ExamForm, ExamForm.id == ExerciseImport.form_id)
        .where(ExamForm.exam_id == exam.id)
    ).all()
    return ExamFiles(exam.id, exam.exam_code, tuple(imports))
