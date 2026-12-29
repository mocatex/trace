"""Copies with AI grades, after going back to the scans (spec §4.4, §5).

A grade is about the pictures the AI got. Changing a graded copy's pages (cut, join, move,
set aside, bring back, split again) or its variant, or removing it, would leave grades about
pictures that are gone: TRACE asks first (409 `copies_graded`), and on the teacher's go-ahead
deletes those copies' grades, with the teacher's own points and approvals for them
(human_grade and review_item go with their AI grade). The AI calls stay stored, with the
pseudonyms they sent. A copy whose report is out can't change at all (services/released.py).
Turning a page or moving a region only makes the grades stale: the next
run grades them again.
"""

from collections.abc import Collection, Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.report import Report
from trace_app.db.models.review import HumanGrade
from trace_app.db.models.scan import Submission
from trace_app.services import audit
from trace_app.services.errors import ConflictError
from trace_app.services.released import check_copies_open


def graded_copies(session: Session, copy_ids: Collection[int]) -> list[int]:
    """Those of these copies that have AI grades, in id order: the Scans and Students steps
    mark them, so the teacher is asked before a change that deletes their grades. Without the
    released ones: for them there's nothing to ask."""
    graded: Sequence[int] = session.scalars(
        select(AnswerSheet.submission_id)
        .join(AIGrade, AIGrade.answer_sheet_id == AnswerSheet.id)
        .where(
            AnswerSheet.submission_id.in_(copy_ids),
            AnswerSheet.submission_id.not_in(select(Report.submission_id)),
        )
        .distinct()
        .order_by(AnswerSheet.submission_id)
    ).all()
    return list(graded)


def check_graded_copies(
    session: Session, exam: Exam, copy_ids: Collection[int], delete_grades: bool
) -> None:
    """Before changing these copies: 409 `copies_released` if one's report is out; 409
    `copies_graded` (the graded ones' ids) unless `delete_grades`, which deletes their grades
    now (in the caller's transaction)."""
    check_copies_open(session.scalars(select(Submission).where(Submission.id.in_(copy_ids))))
    graded: list[int] = graded_copies(session, copy_ids)
    if not graded:
        return
    if not delete_grades:
        raise ConflictError(
            code="copies_graded",
            message=f"{len(graded)} of these copies have AI grades: they'd be deleted",
            ids=graded,
        )
    sheets = select(AnswerSheet.id).where(AnswerSheet.submission_id.in_(graded))
    grades: int = len(
        session.scalars(select(AIGrade.id).where(AIGrade.answer_sheet_id.in_(sheets))).all()
    )
    own: int = len(
        session.scalars(select(HumanGrade.id).where(HumanGrade.answer_sheet_id.in_(sheets))).all()
    )
    session.execute(delete(AIGrade).where(AIGrade.answer_sheet_id.in_(sheets)))
    audit.record(
        session,
        entity=exam,
        action="grades_deleted",
        payload={"copies": list(graded), "grades": grades, "own_grades": own},
    )
