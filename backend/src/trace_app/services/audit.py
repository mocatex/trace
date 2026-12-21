"""Recording audit events. Every service calls `record()` for every change it makes."""

from sqlalchemy.orm import Session

from trace_app.db.base import Base
from trace_app.db.models.audit import AuditEvent
from trace_app.domain.json import JSONObject


def record(
    session: Session,
    entity: Base,
    action: str,
    payload: JSONObject | None = None,
) -> AuditEvent:
    """Add an audit event for `entity` to the session.

    It is saved by the caller's commit, together with the change itself: either both are
    stored or neither.
    """
    if entity.id is None:  # a new row gets its id only when written to the database
        session.flush()
    event = AuditEvent(
        entity_type=entity.__tablename__,
        entity_id=entity.id,
        action=action,
        payload=payload or {},
        class_id=entity.audit_class_id(),
    )
    session.add(instance=event)
    return event
