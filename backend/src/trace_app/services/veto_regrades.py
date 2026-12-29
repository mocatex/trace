"""Grading contested answers again (spec §4.8), without the old points: while any contested answer
is open, nothing here says what an answer had before, and the points of those already graded again
count nowhere yet (`grading.own_grades`), so the teacher can still correct them. Once none is
left, `compare` shows old and new points side by side; from then on the new ones count and stay.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.review import HumanGrade
from trace_app.db.models.veto import VetoItem
from trace_app.services import audit
from trace_app.services.answer_sheets import Answer, answer_of
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import get_exam
from trace_app.services.grading import latest_grades
from trace_app.services.grading_results import answers_by_exercise
from trace_app.services.release import exam_with_reports
from trace_app.services.review import OwnPoints, own_points, store_own
from trace_app.services.scans import copies_in_strip_order
from trace_app.services.totals import CopyTotal, copy_totals
from trace_app.services.veto_items import items_of, regraded

type VetoState = Literal["open", "regraded", "compared"]


@dataclass(frozen=True)
class Change:
    """Before the veto and now."""

    before: Decimal | None
    after: Decimal | None


@dataclass(frozen=True)
class Contested:
    item: VetoItem
    copy_number: int
    variant: str | None
    """Once more than one is in use."""
    state: VetoState
    points: Change | None
    """Only once they were compared."""


@dataclass(frozen=True)
class MarkChange:
    copy_id: int
    copy_number: int
    mark: Change


@dataclass(frozen=True)
class Overview:
    items: list[Contested]
    """In the exam's order, then by copy number."""
    marks: list[MarkChange]
    """By copy number: the copies whose contested exercises are all compared."""


def overview(session: Session, exam_id: int) -> Overview:
    exam: Exam = get_exam(session, exam_id)
    items: list[VetoItem] = items_of(session, exam_id)
    done: set[tuple[int, int]] = regraded(session, {item.submission_id for item in items})
    copies = copies_in_strip_order(session, exam)
    numbers: dict[int, int] = {copy.id: number for number, copy in enumerate(copies, start=1)}
    several: bool = len(exam.forms_in_use) > 1
    compared: bool = any(item.compared_at is not None for item in items)
    before = _results(session, exam, vetoes=False) if compared else _Results({}, {})
    after = _results(session, exam, vetoes=True) if compared else _Results({}, {})
    found: list[Contested] = []
    for item in items:
        key: tuple[int, int] = (item.submission_id, item.exercise_id)
        seen: bool = item.compared_at is not None
        found.append(
            Contested(
                item=item,
                copy_number=numbers[item.submission_id],
                variant=item.exercise.form.label if several else None,
                state="compared" if seen else "regraded" if key in done else "open",
                points=Change(before.points[key], after.points[key]) if seen else None,
            )
        )
    position: dict[int, int] = {}
    for item in items:
        position.setdefault(item.exercise_id, len(position))
    found.sort(key=lambda c: (position[c.item.exercise_id], c.copy_number))
    waiting: set[int] = {c.item.submission_id for c in found if c.state != "compared"}
    return Overview(
        items=found,
        marks=[
            MarkChange(id, numbers[id], Change(before.marks[id], after.marks[id]))
            for id in sorted(
                {c.item.submission_id for c in found} - waiting, key=numbers.__getitem__
            )
        ],
    )


@dataclass(frozen=True)
class _Results:
    points: dict[tuple[int, int], Decimal | None]
    """By copy and exercise."""
    marks: dict[int, Decimal | None]


def _results(session: Session, exam: Exam, *, vetoes: bool) -> _Results:
    answers = answers_by_exercise(session, exam, vetoes=vetoes)
    totals: list[CopyTotal] = copy_totals(exam, answers)
    return _Results(
        points={
            (r.answer.sheet.submission_id, exercise): r.counting_points
            for exercise, results in answers.items()
            for r in results
        },
        marks={total.copy_id: total.mark for total in totals},
    )


@dataclass(frozen=True)
class ToRegrade:
    """What the teacher sees to grade a contested answer again: nothing of the old result."""

    item: VetoItem
    answer: Answer
    given: HumanGrade | None
    """What they entered here already, to correct it."""


def to_regrade(session: Session, item_id: int) -> ToRegrade:
    item: VetoItem = _item(session, item_id)
    sheet: AnswerSheet = _sheet(session, item)
    return ToRegrade(
        item=item,
        answer=answer_of(session, sheet.id),
        given=session.scalar(
            select(HumanGrade)
            .where(HumanGrade.answer_sheet_id == sheet.id, HumanGrade.kind == "veto_regrade")
            .order_by(HumanGrade.id.desc())
            .limit(1)
        ),
    )


def regrade(session: Session, item_id: int, given: OwnPoints) -> Exam:
    """The teacher's new points for a contested answer, or a correction of them. 409
    `veto_compared` once the old ones were shown, `points_invalid`, `exam_not_released`.
    Commits."""
    item: VetoItem = _item(session, item_id)
    exam: Exam = exam_with_reports(session, item.submission.exam_id)
    if item.compared_at is not None:
        raise ConflictError(
            code="veto_compared",
            message="The old points were shown already: the new ones are fixed",
            ids=[item.id],
        )
    sheet: AnswerSheet = _sheet(session, item)
    grade: AIGrade = latest_grades(session, [sheet.id])[sheet.id]  # a released answer has one
    own: HumanGrade = own_points(sheet, item.exercise, grade, given, kind="veto_regrade")
    store_own(session, own, grade, veto=item.id)
    session.commit()
    return exam


def compare(session: Session, exam_id: int) -> None:
    """Shows the old points beside the new ones, which count from now on and are fixed. 409
    `vetoes_open` while a contested answer isn't graded again, `exam_not_released`. Commits."""
    exam: Exam = exam_with_reports(session, exam_id)
    items: list[VetoItem] = items_of(session, exam_id)
    done: set[tuple[int, int]] = regraded(session, {item.submission_id for item in items})
    if left := [i.id for i in items if (i.submission_id, i.exercise_id) not in done]:
        raise ConflictError(
            code="vetoes_open", message="Some contested answers aren't graded again yet", ids=left
        )
    new: list[VetoItem] = [item for item in items if item.compared_at is None]
    for item in new:
        item.compared_at = utc_now()
    if new:
        audit.record(
            session, entity=exam, action="vetoes_compared", payload={"vetoes": [i.id for i in new]}
        )
    session.commit()


def _item(session: Session, item_id: int) -> VetoItem:
    item: VetoItem | None = session.get(entity=VetoItem, ident=item_id)
    if item is None:
        raise NotFoundError(what="veto", id=item_id)
    return item


def _sheet(session: Session, item: VetoItem) -> AnswerSheet:
    return session.scalars(
        select(AnswerSheet).where(
            AnswerSheet.submission_id == item.submission_id,
            AnswerSheet.exercise_id == item.exercise_id,
        )
    ).one()
