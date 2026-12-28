"""The teacher's own points for an evaluation exam (M9, spec §4.11)."""

from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from trace_app.db.base import Base


class ReferencePoints(Base):
    """The points the teacher gave a student for one exercise of a past exam, by hand. The
    AI's grades of an evaluation exam are compared with them. Imported from a CSV file; an
    exercise the teacher didn't grade for a student has no row."""

    __tablename__ = "reference_points"
    __table_args__: tuple[UniqueConstraint | CheckConstraint, ...] = (
        UniqueConstraint("exercise_id", "student_id"),
        CheckConstraint("points >= 0", name="points"),
    )

    exam_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam.id", ondelete="CASCADE"), index=True
    )
    exercise_id: Mapped[int] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey(column="student.id", ondelete="RESTRICT"), index=True
    )
    """Points are exam data: a student who has them can't be deleted (only marked as left)."""
    points: Mapped[Decimal]
