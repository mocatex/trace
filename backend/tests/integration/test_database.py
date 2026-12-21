import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import Column, Engine, Integer, MetaData, Table, inspect, select, text
from sqlalchemy.exc import OperationalError, StatementError

import trace_app.db.models  # noqa: F401 -- all tables on Base.metadata
from trace_app.config import Settings
from trace_app.db.base import Base, UTCDateTime
from trace_app.db.engine import create_db_engine
from trace_app.db.migrate import upgrade_database
from trace_app.main import create_app
from trace_app.storage.data_dir import DataDir
from trace_app.storage.lock import DataDirInUseError


@pytest.fixture
def data_dir(tmp_path: Path) -> DataDir:
    return DataDir(root=tmp_path)


@pytest.fixture
def engine(data_dir: DataDir) -> Iterator[Engine]:
    engine = create_db_engine(path=data_dir.database)
    yield engine
    engine.dispose()  # closes its connections


def current_revision(path: Path) -> str | None:
    engine = create_db_engine(path=path)
    with engine.connect() as connection:
        revision = MigrationContext.configure(connection).get_current_revision()
    engine.dispose()
    return revision


def test_connections_enforce_foreign_keys_and_use_wal(engine: Engine) -> None:
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert connection.execute(text("PRAGMA journal_mode")).scalar() == "wal"


def test_a_failed_schema_change_is_rolled_back_completely(engine: Engine) -> None:
    def migrate_with_an_error() -> None:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE a (id INTEGER PRIMARY KEY)"))
            connection.execute(text("CREATE TABLE a (id INTEGER PRIMARY KEY)"))  # fails

    with pytest.raises(OperationalError):
        migrate_with_an_error()

    assert inspect(engine).get_table_names() == []


def test_datetimes_are_stored_in_utc_and_returned_with_zone(engine: Engine) -> None:
    table = Table(
        "t", MetaData(), Column("id", Integer, primary_key=True), Column("at", UTCDateTime)
    )
    table.create(engine)
    zurich_winter = datetime(2027, 1, 15, 14, 30, tzinfo=timezone(timedelta(hours=1)))

    with engine.begin() as connection:
        connection.execute(table.insert().values(at=zurich_winter))
        stored = connection.execute(text("SELECT at FROM t")).scalar()
        loaded = connection.execute(select(table.c.at)).scalar()

    assert str(stored).startswith("2027-01-15 13:30")  # UTC in the database
    assert loaded == zurich_winter
    assert loaded is not None
    assert loaded.tzinfo == UTC


def test_datetimes_without_zone_are_refused(engine: Engine) -> None:
    table = Table(
        "t", MetaData(), Column("id", Integer, primary_key=True), Column("at", UTCDateTime)
    )
    table.create(engine)

    with pytest.raises(StatementError, match="without time zone"), engine.begin() as connection:
        connection.execute(table.insert().values(at=datetime(2027, 1, 15)))  # noqa: DTZ001


def test_new_database_is_migrated_without_backup(engine: Engine, data_dir: DataDir) -> None:
    revision = upgrade_database(engine=engine, data_dir=data_dir)

    assert revision is not None
    assert current_revision(data_dir.database) == revision
    assert list(data_dir.root.glob("db.sqlite.bak-*")) == []


def test_existing_database_is_backed_up_before_migrating(engine: Engine, data_dir: DataDir) -> None:
    with engine.begin() as connection:  # a database from before any migration
        connection.execute(text("CREATE TABLE note (text TEXT)"))
        connection.execute(text("INSERT INTO note VALUES ('keep me')"))

    upgrade_database(engine=engine, data_dir=data_dir)

    backup = create_db_engine(path=data_dir.database_backup("base"))
    with backup.connect() as connection:
        assert connection.execute(text("SELECT text FROM note")).scalar() == "keep me"
    backup.dispose()


def test_an_earlier_backup_is_never_overwritten(engine: Engine, data_dir: DataDir) -> None:
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE note (text TEXT)"))
    data_dir.database_backup("base").write_text("first backup")

    upgrade_database(engine=engine, data_dir=data_dir)

    assert data_dir.database_backup("base").read_text() == "first backup"


def test_up_to_date_database_is_left_alone(engine: Engine, data_dir: DataDir) -> None:
    upgrade_database(engine=engine, data_dir=data_dir)
    mtime = data_dir.database.stat().st_mtime_ns

    upgrade_database(engine=engine, data_dir=data_dir)

    assert data_dir.database.stat().st_mtime_ns == mtime


def test_migrations_match_the_models(engine: Engine, data_dir: DataDir) -> None:
    """Fails when a model changed without a migration: `uv run alembic revision --autogenerate`."""
    upgrade_database(engine=engine, data_dir=data_dir)

    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_startup_migrates_and_holds_the_lock(settings: Settings) -> None:
    data_dir = DataDir(root=settings.data_dir)

    with TestClient(create_app(settings)):
        assert data_dir.lock_file.exists()
        assert current_revision(data_dir.database) is not None

    assert not data_dir.lock_file.exists()


def test_second_trace_on_the_same_data_refuses_to_start(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(settings)):
        # Both apps run in this one test process; the second pretends to be another process.
        monkeypatch.setattr(os, "getpid", os.getppid)
        with pytest.raises(DataDirInUseError), TestClient(create_app(settings)):
            pass
