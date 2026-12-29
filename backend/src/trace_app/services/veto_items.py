"""Which exercises of an exam are contested (spec §4.8), and which were graded again."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exercise
from trace_app.db.models.review import HumanGrade
from trace_app.db.models.scan import Submission
from trace_app.db.models.veto import VetoItem
from trace_app.services.errors import ConflictError


def items_of(session: Session, exam_id: int) -> list[VetoItem]:
    """The exam's contested exercises, in the exam's order: that's how they are graded again."""
    found = session.scalars(
        select(VetoItem)
        .join(VetoItem.submission)
        .join(VetoItem.exercise)
        .where(Submission.exam_id == exam_id)
        .options(joinedload(VetoItem.submission), joinedload(VetoItem.exercise))
        .order_by(Exercise.form_id, Exercise.position, Exercise.id, VetoItem.id)
    )
    return list(found)


def regraded(session: Session, copy_ids: set[int]) -> set[tuple[int, int]]:
    """(copy, exercise) of the answers graded again after a veto."""
    return {
        (copy, exercise)
        for copy, exercise in session.execute(
            select(AnswerSheet.submission_id, AnswerSheet.exercise_id)
            .join(HumanGrade, HumanGrade.answer_sheet_id == AnswerSheet.id)
            .where(HumanGrade.kind == "veto_regrade", AnswerSheet.submission_id.in_(copy_ids))
        )
    }


def check_all_regraded(session: Session, items: Sequence[VetoItem]) -> None:
    """409 `vetoes_open` while a contested answer isn't graded again."""
    done: set[tuple[int, int]] = regraded(session, {item.submission_id for item in items})
    if left := [i.id for i in items if (i.submission_id, i.exercise_id) not in done]:
        raise ConflictError(
            code="vetoes_open", message="Some contested answers aren't graded again yet", ids=left
        )
