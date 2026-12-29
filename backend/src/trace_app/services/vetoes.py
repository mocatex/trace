"""Contested exercises (spec §4.8): students hand in the file their report made, and the teacher
imports it here.

A file belongs to the student whose report has its token. It only ever adds: an exercise not
contested yet comes in, for one already contested the reason of the file made last counts, and
one graded again already stays as it is. So neither the order of the files nor importing one
twice matters. A file made after the deadline of the student's report changes nothing until the
teacher accepts it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam, Exercise
from trace_app.db.models.report import Report
from trace_app.db.models.review import HumanGrade
from trace_app.db.models.scan import Submission
from trace_app.db.models.school_class import Student
from trace_app.db.models.veto import VetoItem
from trace_app.domain.veto_file import PREVIEW_TOKEN, ContestedExercise, VetoFile
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import get_exam
from trace_app.services.release import KIND, exam_with_reports

type Outcome = Literal[
    "imported",
    "late",  # nothing changed: the teacher has to accept it first
    "nothing_new",  # imported before, or made before a newer one
    "unreadable",
    "preview",  # made with a preview of a report
    "unknown_report",  # e.g. of a release taken back
    "other_exam",
]


@dataclass(frozen=True)
class VetoText:
    """What a student handed in, as text."""

    name: str
    """The file's name; empty: pasted."""
    text: str
    accept_late: bool = False


@dataclass(frozen=True)
class ImportResult:
    name: str
    outcome: Outcome
    student: Student | None = None
    added: int = 0
    """Exercises not contested before; of a late file: what accepting it would add."""
    changed: int = 0
    """Contested before, now with a newer reason."""
    filed_on: date | None = None
    """The day the file was made, where the student is."""
    deadline: date | None = None
    exam_code: str | None = None
    """The exam it belongs to, if that's another one."""


@dataclass(frozen=True)
class Contested:
    item: VetoItem
    regraded: bool


def contested(session: Session, exam_id: int) -> list[Contested]:
    """The exam's contested exercises, by student and then in the exam's order."""
    items: Sequence[VetoItem] = session.scalars(
        select(VetoItem)
        .join(VetoItem.submission)
        .join(VetoItem.exercise)
        .outerjoin(Submission.student)
        .where(Submission.exam_id == exam_id)
        .options(
            joinedload(VetoItem.submission).joinedload(Submission.student),
            joinedload(VetoItem.exercise),
        )
        .order_by(
            Student.last_name,
            Student.first_name,
            VetoItem.submission_id,
            Exercise.position,
            Exercise.id,
        )
    ).all()
    regraded: set[tuple[int, int]] = _regraded(session, {item.submission_id for item in items})
    return [
        Contested(item, regraded=(item.submission_id, item.exercise_id) in regraded)
        for item in items
    ]


def import_files(session: Session, exam_id: int, files: Sequence[VetoText]) -> list[ImportResult]:
    """One result per file: a file that can't be used doesn't hold up the others. 409
    `exam_not_released`. Commits."""
    exam: Exam = exam_with_reports(session, exam_id)
    results: list[ImportResult] = [_import(session, exam, file) for file in files]
    session.commit()
    return results


def remove(session: Session, item_id: int) -> Exam:
    """The exercise isn't contested any more, e.g. because the student changed their mind. 409
    `veto_regraded` once it's graded again, `exam_not_released`. Commits."""
    item: VetoItem | None = session.get(entity=VetoItem, ident=item_id)
    if item is None:
        raise NotFoundError(what="veto", id=item_id)
    exam: Exam = exam_with_reports(session, item.submission.exam_id)
    if (item.submission_id, item.exercise_id) in _regraded(session, {item.submission_id}):
        raise ConflictError(
            code="veto_regraded",
            message="This exercise has been graded again already",
            ids=[item.id],
        )
    audit.record(
        session,
        entity=item,
        action="removed",
        payload={"exercise": item.exercise.label, "reason": item.reason},
    )
    session.delete(instance=item)
    session.commit()
    return exam


def _import(session: Session, exam: Exam, file: VetoText) -> ImportResult:
    try:
        content = VetoFile.model_validate_json(file.text.strip().removeprefix("\ufeff"))
    except ValidationError:
        return ImportResult(file.name, outcome="unreadable")
    if content.report_token == PREVIEW_TOKEN:
        return ImportResult(file.name, outcome="preview")
    report: Report | None = session.scalar(
        select(Report).where(Report.token == content.report_token, Report.kind == KIND)
    )
    if report is None:
        return ImportResult(file.name, outcome="unknown_report")
    copy: Submission = report.submission
    if copy.exam_id != exam.id:
        other: str = get_exam(session, copy.exam_id).exam_code
        return ImportResult(file.name, outcome="other_exam", exam_code=other)

    wanted: dict[int, ContestedExercise] = {int(i.exercise_id): i for i in content.items}
    if not wanted.keys() <= _exercises(session, copy):
        return ImportResult(file.name, outcome="unreadable", student=copy.student)
    before: dict[int, VetoItem] = {
        item.exercise_id: item
        for item in session.scalars(select(VetoItem).where(VetoItem.submission_id == copy.id))
    }
    done: set[int] = {exercise for _, exercise in _regraded(session, {copy.id})}
    added: list[int] = [e for e in wanted if e not in before and e not in done]
    changed: list[int] = [
        e
        for e in wanted
        if e in before
        and e not in done
        and content.created_at > before[e].filed_at
        and wanted[e].reason != before[e].reason
    ]
    filed_on: date = content.created_at.date()  # in the student's time zone, as the form counts
    late: bool = report.deadline is not None and filed_on > report.deadline
    outcome: Outcome = "imported"
    if not added and not changed:
        outcome = "nothing_new"
    elif late and not file.accept_late:
        outcome = "late"
    else:
        for exercise in added:
            _add(session, copy, wanted[exercise], content.created_at, late, file.name)
        for exercise in changed:
            _change(session, before[exercise], wanted[exercise], content.created_at, late, file)
    return ImportResult(
        name=file.name,
        outcome=outcome,
        student=copy.student,
        added=len(added),
        changed=len(changed),
        filed_on=filed_on,
        deadline=report.deadline,
    )


def _add(
    session: Session,
    copy: Submission,
    wanted: ContestedExercise,
    filed_at: datetime,
    late: bool,
    source_file: str,
) -> None:
    item = VetoItem(
        submission=copy,
        exercise_id=int(wanted.exercise_id),
        reason=wanted.reason,
        filed_at=filed_at,
        late=late,
        source_file=source_file,
    )
    session.add(instance=item)
    payload = {"exercise": wanted.exercise_label, "reason": wanted.reason, "late": late}
    audit.record(session, entity=item, action="contested", payload=dict(payload))


def _change(
    session: Session,
    item: VetoItem,
    wanted: ContestedExercise,
    filed_at: datetime,
    late: bool,
    file: VetoText,
) -> None:
    payload = audit.changes(
        old={"reason": item.reason, "late": item.late},
        new={"reason": wanted.reason, "late": late},
    )
    item.reason = wanted.reason
    item.filed_at = filed_at
    item.late = late
    item.source_file = file.name
    audit.record(session, entity=item, action="edited", payload=payload)


def _exercises(session: Session, copy: Submission) -> set[int]:
    """The exercises of the copy's version."""
    return set(
        session.scalars(select(AnswerSheet.exercise_id).where(AnswerSheet.submission_id == copy.id))
    )


def _regraded(session: Session, copy_ids: set[int]) -> set[tuple[int, int]]:
    """(copy, exercise) of the answers graded again after a veto."""
    return {
        (copy, exercise)
        for copy, exercise in session.execute(
            select(AnswerSheet.submission_id, AnswerSheet.exercise_id)
            .join(HumanGrade, HumanGrade.answer_sheet_id == AnswerSheet.id)
            .where(HumanGrade.kind == "veto_regrade", AnswerSheet.submission_id.in_(copy_ids))
        )
    }
