"""The teacher's part of the grades (spec §4.6): their own points, and which answers they
checked.

Both only refer to an AI grade, which stays as it is. Rows are never changed (triggers,
migration 0034): entering points again adds a row, and the latest one counts. They go with the
AI grade they were made for, when a graded copy changes (services/graded_copies.py).
"""

from decimal import Decimal
from typing import override

from sqlalchemy import JSON, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.domain.json import JSONObject


class HumanGrade(Base):
    """The teacher's own points for one answer. The latest one is the answer's result, whatever
    the AI says before or after."""

    __tablename__ = "human_grade"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint("kind IN ('review_override', 'veto_regrade')", name="kind"),
        CheckConstraint(
            "reason IN ('misread', 'too_strict', 'too_generous', 'rubric_unclear', 'other')",
            name="reason",
        ),
        CheckConstraint("points >= 0", name="points"),
    )

    answer_sheet_id: Mapped[int] = mapped_column(
        ForeignKey(column="answer_sheet.id", ondelete="CASCADE"), index=True
    )
    ai_grade_id: Mapped[int] = mapped_column(
        ForeignKey(column="ai_grade.id", ondelete="CASCADE"), index=True
    )
    """The answer's latest AI grade at that time."""
    rubric_version_id: Mapped[int] = mapped_column(
        ForeignKey(column="rubric_version.id", ondelete="CASCADE")
    )
    """The rubric whose criteria the points are for."""
    kind: Mapped[str]
    """"review_override" in the review, "veto_regrade" after a veto."""
    points: Mapped[Decimal]
    breakdown: Mapped[list[JSONObject]] = mapped_column(JSON)
    """Per criterion, in the rubric's order: {"criterion_id", "points", "comment"}."""
    feedback: Mapped[str] = mapped_column(default="")
    """For the student, like the comments."""
    reason: Mapped[str | None]
    """Why the AI's points were changed (domain/review.py, `OverrideReason`); None if they
    weren't, or if the AI hadn't graded the answer."""
    note: Mapped[str] = mapped_column(default="")
    """More about the reason, only for the teacher."""

    answer_sheet: Mapped[AnswerSheet] = relationship()

    @override
    def audit_exam_id(self) -> int | None:
        return self.answer_sheet.audit_exam_id()


class ReviewItem(Base):
    """One decision in the review: the teacher approved an AI grade, or entered their own points
    instead. An approval is for that one AI grade: a newer one has to be checked again. Taking
    an approval back deletes its row (the audit log keeps both)."""

    __tablename__ = "review_item"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint(
            "reason IN ('flag', 'consistency', 'few_answers', 'sample')", name="reason"
        ),
        CheckConstraint("outcome IN ('approved', 'overridden')", name="outcome"),
        CheckConstraint("(outcome = 'overridden') = (human_grade_id IS NOT NULL)", name="own"),
    )

    answer_sheet_id: Mapped[int] = mapped_column(
        ForeignKey(column="answer_sheet.id", ondelete="CASCADE"), index=True
    )
    ai_grade_id: Mapped[int] = mapped_column(
        ForeignKey(column="ai_grade.id", ondelete="CASCADE"), index=True
    )
    human_grade_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="human_grade.id", ondelete="CASCADE")
    )
    reason: Mapped[str | None]
    """Why the answer was in the review set then; None if it wasn't."""
    outcome: Mapped[str]
