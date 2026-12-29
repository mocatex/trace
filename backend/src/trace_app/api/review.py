"""The teacher's review (spec §4.6): the review set and what was decided, approving AI grades,
and entering own points."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import AnswerDetailOut, answer_result
from trace_app.domain.points import Points
from trace_app.domain.review import OverrideReason, ReviewReason, ReviewState
from trace_app.services import review
from trace_app.services.review import OwnPoints

router = APIRouter(tags=["review"], responses=ERROR_RESPONSES)

type Text = Annotated[str, Field(max_length=5000)]


class ReviewItemOut(BaseModel):
    sheet_id: int
    copy_id: int
    exercise_id: int
    grade_id: int
    """The answer's latest AI grade: the one to approve."""
    outcome: str
    """That grade's: "graded", "blank" (approved together) or "failed" (needs own points)."""
    reason: ReviewReason | None
    """Why it's in the review set; None: it isn't, but the teacher decided on it."""
    state: ReviewState


class ReviewOut(BaseModel):
    items: list[ReviewItemOut]
    """By copy and exercise."""
    open: int
    """Answers still to check."""


@router.get(path="/exams/{exam_id}/review")
def get_review(exam_id: int, session: SessionDep) -> ReviewOut:
    """The review set, and every other answer the teacher decided on."""
    items: list[ReviewItemOut] = [
        ReviewItemOut(
            sheet_id=entry.sheet.id,
            copy_id=entry.sheet.submission_id,
            exercise_id=entry.sheet.exercise_id,
            grade_id=entry.grade.id,
            outcome=entry.grade.outcome,
            reason=entry.reason,
            state=entry.state,
        )
        for entry in review.review_entries(session, exam_id)
    ]
    return ReviewOut(items=items, open=sum(item.state == "open" for item in items))


class GradesIn(BaseModel):
    grade_ids: list[int] = Field(min_length=1, max_length=5000)


@router.post(path="/exams/{exam_id}/review/approve")
def approve(exam_id: int, body: GradesIn, session: SessionDep) -> ReviewOut:
    """Approves AI grades, all or none. 409 `grade_replaced`, `grade_out_of_date`,
    `grade_failed`, `answer_has_own_points`, `exam_not_in_review`."""
    review.approve(session, exam_id, body.grade_ids)
    return get_review(exam_id, session)


@router.post(path="/exams/{exam_id}/review/take-back")
def take_back(exam_id: int, body: GradesIn, session: SessionDep) -> ReviewOut:
    """Takes approvals back. 409 `exam_not_in_review`."""
    review.take_back(session, exam_id, body.grade_ids)
    return get_review(exam_id, session)


class OwnCriterionIn(BaseModel):
    points: Points
    comment: Text = ""


class OwnGradeIn(BaseModel):
    ai_grade_id: int
    """The AI grade the teacher saw."""
    breakdown: dict[str, OwnCriterionIn]
    """By criterion id: every criterion of the confirmed rubric."""
    feedback: Text = ""
    reason: OverrideReason | None = None
    """Required when the AI's points are changed."""
    note: Text = ""


@router.post(path="/answer-sheets/{sheet_id}/own-grade", status_code=status.HTTP_201_CREATED)
def enter_own_grade(sheet_id: int, body: OwnGradeIn, session: SessionDep) -> AnswerDetailOut:
    """The teacher's own points: the answer's result from now on. 409 `points_invalid`,
    `reason_missing`, `grade_replaced`, `exam_not_in_review`."""
    review.override(
        session,
        sheet_id,
        body.ai_grade_id,
        OwnPoints(
            points={id: Decimal(c.points) for id, c in body.breakdown.items()},
            comments={id: c.comment for id, c in body.breakdown.items()},
            feedback=body.feedback,
            reason=body.reason,
            note=body.note,
        ),
    )
    return answer_result(sheet_id, session)
