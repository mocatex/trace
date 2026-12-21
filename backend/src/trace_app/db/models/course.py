"""Modules (the catalog) and courses (a class taking a module in a term)."""

from datetime import datetime
from typing import override

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base, UpdatedAtMixin
from trace_app.db.models.school_class import SchoolClass


class Module(UpdatedAtMixin, Base):
    """E.g. code "m319", name "Applikationen entwerfen und entwickeln"."""

    __tablename__ = "module"

    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str | None]
    """Optional; usually long, so shown small next to the code."""
    archived_at: Mapped[datetime | None]
    """Set when archived (e.g. the module plan changed): read-only, hidden from the default
    list, can't be chosen for new courses. Its existing courses stay as they are."""


class Course(UpdatedAtMixin, Base):
    """One class taking one module in one term, e.g. INF23a · m319 · 2026/27.

    All students of the class who haven't left take the course. Exams belong to a course.
    """

    __tablename__ = "course"
    __table_args__: tuple[UniqueConstraint] = (UniqueConstraint("class_id", "module_id", "term"),)

    class_id: Mapped[int] = mapped_column(
        ForeignKey(column="school_class.id", ondelete="CASCADE")
    )  # no own index: the unique constraint below starts with class_id and serves as one
    module_id: Mapped[int] = mapped_column(
        ForeignKey(column="module.id", ondelete="RESTRICT"),  # a module in use can't be deleted
        index=True,
    )
    term: Mapped[str]
    """A school year ("2026/27"), a semester ("HS26") or any other text."""

    school_class: Mapped[SchoolClass] = relationship()
    module: Mapped[Module] = relationship()

    @override
    def audit_class_id(self) -> int | None:
        return self.class_id
