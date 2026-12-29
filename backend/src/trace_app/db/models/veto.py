"""The exercises students contest after the release (spec §4.8)."""

from datetime import datetime
from typing import override

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base, UpdatedAtMixin
from trace_app.db.models.exam import Exercise
from trace_app.db.models.scan import Submission


class VetoItem(UpdatedAtMixin, Base):
    """One exercise a student contests, from their veto file (domain/veto_file.py). It's done
    once the answer has points of the kind `veto_regrade` (`HumanGrade`); from then on it stays
    as it is."""

    __tablename__ = "veto_item"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("submission_id", "exercise_id"),  # each exercise at most once
    )

    submission_id: Mapped[int] = mapped_column(
        ForeignKey(column="submission.id", ondelete="CASCADE")
    )  # no own index: the unique constraint starts with submission_id and serves as one
    exercise_id: Mapped[int] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE"), index=True
    )
    reason: Mapped[str]
    """The student's words."""
    filed_at: Mapped[datetime]
    """When the file was made, by the clock of the student's device."""
    late: Mapped[bool]
    """Made after the deadline as it was at the import; the teacher accepted it anyway."""
    source_file: Mapped[str]
    """The file's name; empty: pasted as text."""

    compared_at: Mapped[datetime | None] = mapped_column(default=None)
    """When the teacher, done with all, saw the old points beside the new ones: from then on the
    new ones count and can't be corrected any more."""

    submission: Mapped[Submission] = relationship()
    exercise: Mapped[Exercise] = relationship()

    @override
    def audit_class_id(self) -> int | None:
        return self.submission.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.submission.exam_id
