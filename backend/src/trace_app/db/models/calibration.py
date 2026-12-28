"""Calibration examples (spec §4.5, optional): answers the teacher grades by hand before the
run; every grading call of the exercise gets them as worked examples (llm/prompting.py).

TRACE suggests the answers (services/calibration.py); the teacher swaps, removes and grades
them. The AI grades the examples too, and its points count. Changing an example makes the
exercise's AI grades out of date (it's part of each answer's input version).
"""

from typing import override

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exercise


class CalibrationExample(Base):
    """One answer of an exercise, chosen as a calibration example, with the teacher's points
    (none yet while it isn't graded)."""

    __tablename__ = "calibration_example"

    exercise_id: Mapped[int] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE"), index=True
    )
    answer_sheet_id: Mapped[int] = mapped_column(
        ForeignKey(column="answer_sheet.id", ondelete="CASCADE"), unique=True
    )
    rubric_version_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="rubric_version.id", ondelete="CASCADE")
    )
    """The rubric version it was graded on; None while it isn't graded."""
    breakdown: Mapped[list[dict[str, object]]] = mapped_column(JSON, default=list)
    """Per criterion of that rubric, in its order: {"criterion_id", "points"}."""
    comment: Mapped[str] = mapped_column(default="")
    """Why these points, in a sentence or two (optional); the AI reads it."""

    exercise: Mapped[Exercise] = relationship()
    answer_sheet: Mapped[AnswerSheet] = relationship()

    @override
    def audit_class_id(self) -> int | None:
        return self.exercise.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.exercise.audit_exam_id()
