"""Audit trail: one row per change, never changed afterwards."""

from sqlalchemy import JSON, Index
from sqlalchemy.orm import Mapped, mapped_column

from trace_app.db.base import Base
from trace_app.domain.json import JSONObject


class AuditEvent(Base):
    """What changed, when, with the details in `payload`.

    A database trigger (migration 0002) refuses every UPDATE. Rows disappear only when the
    teacher permanently deletes their class or exam (class_id/exam_id, added with those tables).
    """

    __tablename__ = "audit_event"
    __table_args__ = (Index(None, "entity_type", "entity_id"),)  # "all events of this student"

    entity_type: Mapped[str]
    """Table of the changed row, e.g. "student"."""
    entity_id: Mapped[int]
    action: Mapped[str]
    """What happened, e.g. "created", "renamed", "deleted"."""
    payload: Mapped[JSONObject] = mapped_column(JSON, default=dict)
    """Details, e.g. {"from": "M3a", "to": "M3A"}."""
