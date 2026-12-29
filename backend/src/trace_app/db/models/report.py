"""The student reports of a released exam (spec §4.7)."""

from datetime import date, datetime
from typing import override

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base, UpdatedAtMixin
from trace_app.db.models.scan import Submission


class Report(UpdatedAtMixin, Base):
    """A copy's report. Created by a release, deleted when that is taken back (possible until
    the first one of it is sent)."""

    __tablename__ = "report"
    __table_args__: tuple[UniqueConstraint | CheckConstraint, ...] = (
        UniqueConstraint("submission_id", "kind"),
        CheckConstraint("kind IN ('provisional', 'final')", name="kind"),
    )

    submission_id: Mapped[int] = mapped_column(
        ForeignKey(column="submission.id", ondelete="CASCADE")
    )  # no own index: the unique constraint starts with submission_id and serves as one
    kind: Mapped[str]
    token: Mapped[str] = mapped_column(unique=True)
    """Random; names the report in the student's veto file, so that needs no name."""
    file_name: Mapped[str]
    deadline: Mapped[date | None] = mapped_column(default=None)
    """The last day the student can contest; None: not set (yet)."""
    file_deadline: Mapped[date | None] = mapped_column(default=None)
    """The deadline the file says. A report already sent keeps it when the deadline changes."""
    sent_at: Mapped[datetime | None] = mapped_column(default=None)
    """Ticked off by the teacher, who sends the reports themselves."""

    release: Mapped[int] = mapped_column(default=1, server_default="1")
    """1 for the class; a late exam's report comes with a later release, numbered on."""

    submission: Mapped[Submission] = relationship(back_populates="reports")

    @override
    def audit_class_id(self) -> int | None:
        return self.submission.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.submission.exam_id
