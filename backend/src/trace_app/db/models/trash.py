"""The trash (spec §4.12): one entry per deleted class or exam."""

from sqlalchemy import CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column

from trace_app.db.base import Base


class TrashEntry(Base):
    """Something the teacher deleted, until they restore it or delete it for good; `created_at`
    is when. The deleted rows point here (`Trashable.trash_id`): an exam, or a class with its
    courses and exams."""

    __tablename__ = "trash_entry"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint("kind IN ('class', 'exam')", name="kind"),
    )

    kind: Mapped[str]
    folder: Mapped[str] = mapped_column(unique=True)
    """Its folder in the data directory's trash, e.g. "2026-12-29-M319-INF23A-01"."""
