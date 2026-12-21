"""All ORM models. Each model module is imported here, so Alembic sees every table."""

from trace_app.db.models.audit import AuditEvent

__all__: list[str] = ["AuditEvent"]
