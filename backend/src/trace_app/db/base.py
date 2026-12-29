"""The base every ORM model inherits from: integer id, created_at, UTC datetimes, points."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import ClassVar, Final, override

from sqlalchemy import DateTime, Dialect, Float, ForeignKey, MetaData, Table, event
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


class PointsType(TypeDecorator[Decimal]):
    """Points (`Decimal`, at most two places) stored as a plain number.

    SQLite has no decimal type. A float holds every two-place value closely enough that its
    shortest form ("4.25", "0.1") gives back the exact decimal, so the database stays readable
    and points come back exact.
    """

    impl = Float
    cache_ok = True

    @override
    def process_bind_param(self, value: Decimal | None, dialect: Dialect) -> float | None:
        if value is None:
            return None
        if value != value.quantize(Decimal("0.01")):
            raise ValueError(f"points with more than two decimal places: {value}")
        return float(value)

    @override
    def process_result_value(self, value: float | None, dialect: Dialect) -> Decimal | None:
        return Decimal(str(value)) if value is not None else None


class Base(DeclarativeBase):
    """Every table gets an integer `id`, never used again (see `_never_reuse_ids`), and
    `created_at`."""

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
        datetime: UTCDateTime,  # Mapped[datetime] -> UTCDateTime column
        Decimal: PointsType,  # Mapped[Decimal] -> PointsType column
    }

    # sort_order: in tables and migrations, id comes first and the timestamps come last.
    id: Mapped[int] = mapped_column(primary_key=True, sort_order=-1)
    created_at: Mapped[datetime] = mapped_column(default=utc_now, sort_order=1)

    def audit_class_id(self) -> int | None:
        """The class this row belongs to, stored on its audit events (deleted with the class)."""
        return None

    def audit_exam_id(self) -> int | None:
        """The exam this row belongs to, stored on its audit events (deleted with the exam)."""
        return None


@event.listens_for(Table, "after_parent_attach")
def _never_reuse_ids(table: Table, parent: object) -> None:
    """Every table of TRACE gets SQLite's AUTOINCREMENT: a deleted row's id is never given to a
    new row (migrations 0014 and 0015). Without it, SQLite gives a new row the id of a deleted
    row that had the highest id: a new upload's pages got the picture addresses of deleted
    pages, and audit events (which keep the id of what they're about) seemed to belong to a
    new student with a removed student's id."""
    if parent is Base.metadata:
        table.dialect_kwargs["sqlite_autoincrement"] = True


class Archivable(Base):
    """For tables whose rows can be archived: read-only and hidden from the default views
    until unarchived (spec §4.12). See `set_archived` in services/batch.py."""

    __abstract__ = True

    archived_at: Mapped[datetime | None]
    """Set when archived, None while active."""


class Trashable:
    """For tables whose rows can be in the trash (services/trash.py). Every query leaves those
    rows out by itself (`hide_trash` in db/engine.py), unless it asks for them with
    `WITH_TRASH`."""

    trash_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="trash_entry.id", ondelete="RESTRICT"), index=True, default=None
    )
    """The deletion that put it there; None: not in the trash."""


WITH_TRASH: Final[dict[str, bool]] = {"with_trash": True}
"""Execution options for a query that also finds what's in the trash."""


class UpdatedAtMixin:
    """For tables whose rows can change (not for grades or audit events, which never do)."""

    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now, sort_order=2)
