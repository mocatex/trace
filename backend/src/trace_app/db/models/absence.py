"""Students marked absent from an exam (Students step)."""

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from trace_app.db.base import Base


class Absence(Base):
    """A student of the exam's class who has no copy because they were absent: they don't
    count as missing, and the marks say "absent". Gone when a copy is matched to them."""

    __tablename__ = "absence"
    __table_args__: tuple[UniqueConstraint, ...] = (UniqueConstraint("exam_id", "student_id"),)

    exam_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam.id", ondelete="CASCADE"), index=True
    )
    student_id: Mapped[int] = mapped_column(
        ForeignKey(column="student.id", ondelete="RESTRICT"), index=True
    )
    """A student marked absent is exam data: they can't be deleted (only marked as left)."""
    late_form_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="exam_form.id", ondelete="SET NULL"), index=True, default=None
    )
    """They write the exam later, this version of it (services/late_exams.py); None: just
    absent."""
