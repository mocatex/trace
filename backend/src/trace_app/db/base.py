"""The base every ORM model inherits from: integer id, created_at, UTC datetimes."""

from datetime import UTC, datetime
from typing import ClassVar, override

from sqlalchemy import DateTime, Dialect, MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


def utc_now() -> datetime:
    return datetime.now(tz=UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Datetimes stored in UTC and returned with their time zone.

    SQLite has no time-zone type: without this, datetimes come back without a zone, and
    comparing them with zoned ones fails.
    """

    impl = DateTime
    cache_ok = True

    @override
    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("datetime without time zone; use utc_now() or a zoned datetime")
        return value.astimezone(UTC).replace(tzinfo=None)

    @override
    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return value.replace(tzinfo=UTC) if value is not None else None


class Base(DeclarativeBase):
    """Every table gets an integer `id` and `created_at`."""

    # Fixed names for constraints and indexes, so migrations can refer to them later.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map: ClassVar[dict[type, type]] = {
        datetime: UTCDateTime
    }  # Mapped[datetime] -> UTCDateTime column

    # sort_order: in tables and migrations, id comes first and the timestamps come last.
    id: Mapped[int] = mapped_column(primary_key=True, sort_order=-1)
    created_at: Mapped[datetime] = mapped_column(default=utc_now, sort_order=1)

    def audit_class_id(self) -> int | None:
        """The class this row belongs to, stored on its audit events (deleted with the class)."""
        return None


class Archivable(Base):
    """For tables whose rows can be archived: read-only and hidden from the default views
    until unarchived (spec §4.12). See `set_archived` in services/batch.py."""

    __abstract__ = True

    archived_at: Mapped[datetime | None]
    """Set when archived, None while active."""


class UpdatedAtMixin:
    """For tables whose rows can change (not for grades or audit events, which never do)."""

    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now, sort_order=2)
