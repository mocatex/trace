"""Classes and their students."""

from datetime import datetime
from typing import override

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base, UpdatedAtMixin


class SchoolClass(UpdatedAtMixin, Base):
    """A group of students that stays together over the years, e.g. "INF23a"."""

    __tablename__ = "school_class"

    name: Mapped[str] = mapped_column(unique=True)
    archived_at: Mapped[datetime | None]
    """Set when archived: read-only and hidden from the default views (spec §4.12)."""
    students: Mapped[list[Student]] = relationship(
        back_populates="school_class",
        cascade="all, delete-orphan",
        passive_deletes=True,  # the database deletes them (ON DELETE CASCADE)
    )

    @override
    def audit_class_id(self) -> int | None:
        return self.id


class Student(UpdatedAtMixin, Base):
    """Never part of anything sent to an LLM (spec §9)."""

    __tablename__ = "student"

    class_id: Mapped[int] = mapped_column(
        ForeignKey(column="school_class.id", ondelete="CASCADE"), index=True
    )
    last_name: Mapped[str]
    first_name: Mapped[str]
    student_number: Mapped[str | None]
    left_at: Mapped[datetime | None]
    """When the student left the class: data stays, shown greyed out, skipped by new exams."""

    school_class: Mapped[SchoolClass] = relationship(back_populates="students")

    @override
    def audit_class_id(self) -> int | None:
        return self.class_id
