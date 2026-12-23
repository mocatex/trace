"""Background jobs (build plan §3.7): rendering scans, grading, … Resumed after a restart."""

from datetime import datetime
from typing import override

from sqlalchemy import JSON, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base, UpdatedAtMixin
from trace_app.db.models.exam import Exam
from trace_app.domain.jobs import JobStatus, PauseReason
from trace_app.domain.json import JSONObject


def _values(enum: type[JobStatus] | type[PauseReason]) -> str:
    return ", ".join(f"'{member.value}'" for member in enum)


class Job(UpdatedAtMixin, Base):
    """One piece of background work, done item by item (e.g. one page or one answer each).

    Each item stores its result in its own transaction, so a stop loses at most the items that
    were running; the job then skips what's done and continues (the worker in `jobs/`).
    """

    __tablename__ = "job"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint(f"status IN ({_values(JobStatus)})", name="status"),
        CheckConstraint(f"pause_reason IN ({_values(PauseReason)})", name="pause_reason"),
        CheckConstraint("done >= 0 AND (total IS NULL OR done <= total)", name="progress"),
    )

    type: Mapped[str]
    """Which handler runs it, e.g. "render_upload" (`jobs/registry.py`)."""
    exam_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="exam.id", ondelete="CASCADE"), index=True
    )
    """The exam it works on; its jobs go when the exam is deleted. None: e.g. the demo job."""
    status: Mapped[str] = mapped_column(default=JobStatus.QUEUED.value)
    done: Mapped[int] = mapped_column(default=0)
    total: Mapped[int | None]
    """Known once the job has started (how many items there are)."""
    payload: Mapped[JSONObject] = mapped_column(JSON, default=dict)
    """What the handler needs, e.g. `{"upload_id": 3}`."""
    start_at: Mapped[datetime | None]
    """Set: waits as `scheduled` until then."""
    end_at: Mapped[datetime | None]
    """Set: pauses by itself at this time (night runs)."""
    pause_reason: Mapped[str | None]
    resume_after: Mapped[datetime | None]
    """After a usage limit: continues by itself at this time."""
    error: Mapped[str | None]
    """Why it failed."""
    finished_at: Mapped[datetime | None]

    exam: Mapped[Exam | None] = relationship()

    @override
    def audit_class_id(self) -> int | None:
        return self.exam.audit_class_id() if self.exam else None

    @override
    def audit_exam_id(self) -> int | None:
        return self.exam_id
