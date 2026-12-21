"""All ORM models. Each model module is imported here, so Alembic sees every table."""

from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.course import Course, Module
from trace_app.db.models.school_class import SchoolClass, Student

__all__: list[str] = ["AuditEvent", "Course", "Module", "SchoolClass", "Student"]
