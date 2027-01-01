import os
import re
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import Column, Engine, Integer, MetaData, Table, inspect, select, text
from sqlalchemy.exc import OperationalError, StatementError
from sqlalchemy.sql.base import ReadOnlyColumnCollection

import trace_app.db.models  # noqa: F401 -- all tables on Base.metadata
from trace_app import main
from trace_app.config import Settings
from trace_app.db import migrate
from trace_app.db.base import Base, UTCDateTime
from trace_app.db.engine import ForeignKeyViolationError, check_foreign_keys, create_db_engine
from trace_app.db.migrate import (
    BackupError,
    DatabaseTooNewError,
    alembic_config,
    upgrade_database,
)
from trace_app.main import create_app
from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import partial_path
from trace_app.storage.lock import DataDirInUseError, DataDirNotHeldError


@pytest.fixture
def data_dir(tmp_path: Path) -> DataDir:
    return DataDir(root=tmp_path)


@pytest.fixture
def engine(data_dir: DataDir) -> Iterator[Engine]:
    engine: Engine = create_db_engine(path=data_dir.database)
    yield engine
    engine.dispose()  # closes its connections


def current_revision(path: Path) -> str | None:
    engine: Engine = create_db_engine(path=path)
    with engine.connect() as connection:
        revision: str | None = MigrationContext.configure(connection).get_current_revision()
    engine.dispose()
    return revision


def test_connections_enforce_foreign_keys_and_use_wal(engine: Engine) -> None:
    with engine.connect() as connection:
        assert connection.execute(statement=text(text="PRAGMA foreign_keys")).scalar() == 1
        assert connection.execute(statement=text(text="PRAGMA journal_mode")).scalar() == "wal"


def test_a_failed_schema_change_is_rolled_back_completely(engine: Engine) -> None:
    def migrate_with_an_error() -> None:
        with engine.begin() as connection:
            connection.execute(statement=text(text="CREATE TABLE a (id INTEGER PRIMARY KEY)"))
            connection.execute(
                statement=text(text="CREATE TABLE a (id INTEGER PRIMARY KEY)")
            )  # fails

    with pytest.raises(expected_exception=OperationalError):
        migrate_with_an_error()

    assert inspect(subject=engine).get_table_names() == []


def test_datetimes_are_stored_in_utc_and_returned_with_zone(engine: Engine) -> None:
    table: Table[ReadOnlyColumnCollection[str, Column[Any]]] = Table(
        "t", MetaData(), Column("id", Integer, primary_key=True), Column("at", UTCDateTime)
    )
    table.create(bind=engine)
    zurich_winter = datetime(
        year=2027, month=1, day=15, hour=14, minute=30, tzinfo=timezone(offset=timedelta(hours=1))
    )

    with engine.begin() as connection:
        connection.execute(statement=table.insert().values(at=zurich_winter))
        stored: Any | None = connection.execute(statement=text(text="SELECT at FROM t")).scalar()
        loaded: Any | None = connection.execute(statement=select(table.c.at)).scalar()

    assert str(object=stored).startswith("2027-01-15 13:30")  # UTC in the database
    assert loaded == zurich_winter
    assert loaded is not None
    assert loaded.tzinfo == UTC


def test_datetimes_without_zone_are_refused(engine: Engine) -> None:
    table: Table[ReadOnlyColumnCollection[str, Column[Any]]] = Table(
        "t", MetaData(), Column("id", Integer, primary_key=True), Column("at", UTCDateTime)
    )
    table.create(bind=engine)

    with (
        pytest.raises(expected_exception=StatementError, match="without time zone"),
        engine.begin() as connection,
    ):
        connection.execute(statement=table.insert().values(at=datetime(year=2027, month=1, day=15)))  # noqa: DTZ001


def test_new_database_is_migrated_without_backup(engine: Engine, data_dir: DataDir) -> None:
    revision: str | None = upgrade_database(data_dir=data_dir)

    assert revision is not None
    assert current_revision(path=data_dir.database) == revision
    assert list(data_dir.root.rglob(pattern="db.sqlite.bak-*")) == []


def test_existing_database_is_backed_up_before_migrating(engine: Engine, data_dir: DataDir) -> None:
    with engine.begin() as connection:  # a database from before any migration
        connection.execute(statement=text(text="CREATE TABLE note (text TEXT)"))
        connection.execute(statement=text(text="INSERT INTO note VALUES ('keep me')"))

    upgrade_database(data_dir=data_dir)

    [backup] = backups(data_dir)
    assert re.fullmatch(r"db\.sqlite\.bak-base-\d{4}-\d\d-\d\d-\d{6}", backup.name)
    assert notes(backup) == ["keep me"]


def backups(data_dir: DataDir) -> list[Path]:
    return sorted(data_dir.backups.iterdir())


def notes(path: Path) -> list[str]:
    with closing(sqlite3.connect(f"{path.as_uri()}?immutable=1", uri=True)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        return [str(row[0]) for row in connection.execute("SELECT text FROM note")]


def write_note(engine: Engine, note: str) -> None:
    """In a database from before any migration, so there is something to migrate."""
    with engine.begin() as connection:
        connection.execute(statement=text(text="CREATE TABLE IF NOT EXISTS note (text TEXT)"))
        connection.execute(
            statement=text(text="INSERT INTO note VALUES (:t)"), parameters={"t": note}
        )


def test_every_migration_gets_a_backup_of_its_own(engine: Engine, data_dir: DataDir) -> None:
    """Also if an old backup of the same revision is there, e.g. because one was restored."""
    write_note(engine, "today")
    data_dir.backups.mkdir()
    old: Path = data_dir.backups / "db.sqlite.bak-base"  # as named until 0.1.2
    old.write_text("months ago")

    upgrade_database(data_dir)

    assert old.read_text() == "months ago"
    assert [notes(path) for path in backups(data_dir) if path != old] == [["today"]]


def test_a_half_written_backup_is_never_taken_for_a_whole_one(
    engine: Engine, data_dir: DataDir
) -> None:
    write_note(engine, "today")
    data_dir.backups.mkdir()
    partial: Path = partial_path(data_dir.new_database_backup("base"))
    for leftover in (
        partial,
        partial.with_name(f"{partial.name}-journal"),
    ):  # a crash while copying
        leftover.write_bytes(b"half a file")

    upgrade_database(data_dir)

    [backup] = backups(data_dir)
    assert notes(backup) == ["today"]


def test_a_failed_migration_leaves_one_backup_however_often_it_is_tried(
    engine: Engine, data_dir: DataDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Docker starts TRACE again and again; meanwhile an older TRACE may have been used."""

    def fail(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("a mistake in a migration")

    with monkeypatch.context() as broken:
        broken.setattr(target=command, name="upgrade", value=fail)
        for note in ("first", "second"):
            write_note(engine, note)
            with pytest.raises(expected_exception=RuntimeError, match="a mistake"):
                upgrade_database(data_dir)
    [waiting] = backups(data_dir)
    assert waiting == data_dir.new_database_backup("base")
    assert notes(waiting) == ["first", "second"]

    upgrade_database(data_dir)

    [backup] = backups(data_dir)
    assert backup != waiting
    assert notes(backup) == ["first", "second"]


def test_a_stop_right_after_the_migration_keeps_its_backup(
    engine: Engine, data_dir: DataDir
) -> None:
    write_note(engine, "today")
    upgrade_database(data_dir)
    [backup] = backups(data_dir)
    backup.rename(data_dir.new_database_backup("base"))  # as if it hadn't got its final name

    upgrade_database(data_dir)

    assert backups(data_dir) == [backup]


@pytest.mark.parametrize("problem", ["damaged", "no space"])
def test_without_a_good_backup_nothing_is_migrated(
    engine: Engine, data_dir: DataDir, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    write_note(engine, "today")

    copy_database = migrate._copy_database

    def copy(source: Path, target: Path) -> None:
        if problem == "no space":
            raise sqlite3.OperationalError("database or disk is full")
        copy_database(source, target)
        whole: bytes = target.read_bytes()
        target.write_bytes(whole[:-3000] + b"x" * 3000)

    monkeypatch.setattr(target=migrate, name="_copy_database", value=copy)
    with pytest.raises(expected_exception=BackupError, match="nothing was changed"):
        upgrade_database(data_dir)

    assert current_revision(data_dir.database) is None
    assert not data_dir.new_database_backup("base").exists()


def test_database_from_a_newer_trace_is_refused_without_backup(
    engine: Engine, data_dir: DataDir
) -> None:
    upgrade_database(data_dir=data_dir)
    with engine.begin() as connection:  # as if a newer TRACE had migrated it further
        connection.execute(statement=text(text="UPDATE alembic_version SET version_num = '9999'"))

    with pytest.raises(expected_exception=DatabaseTooNewError, match="revision 9999"):
        upgrade_database(data_dir=data_dir)

    assert not data_dir.backups.exists()


def test_up_to_date_database_is_left_alone(engine: Engine, data_dir: DataDir) -> None:
    upgrade_database(data_dir=data_dir)
    mtime = data_dir.database.stat().st_mtime_ns

    upgrade_database(data_dir=data_dir)

    assert data_dir.database.stat().st_mtime_ns == mtime


def test_migrations_match_the_models(engine: Engine, data_dir: DataDir) -> None:
    """Fails when a model changed without a migration: `uv run alembic revision --autogenerate`."""
    upgrade_database(data_dir=data_dir)

    with engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_no_table_ever_gives_a_deleted_rows_id_to_a_new_row(
    engine: Engine, data_dir: DataDir
) -> None:
    """SQLite AUTOINCREMENT on every table (models: db/base.py; migrations 0014 and 0015):
    else a new row gets the id of a deleted row that had the highest id, e.g. a new student
    the id, and so the audit events, of a removed student."""
    upgrade_database(data_dir=data_dir)
    assert all(t.dialect_options["sqlite"]["autoincrement"] for t in Base.metadata.tables.values())

    with engine.begin() as connection:
        tables: dict[str, str] = {
            str(name): str(sql)
            for name, sql in connection.execute(
                statement=text(
                    text="SELECT name, sql FROM sqlite_master WHERE type = 'table' "
                    "AND name NOT IN ('alembic_version', 'sqlite_sequence')"
                )
            ).all()
        }
        assert set(tables) == set(Base.metadata.tables)
        assert [name for name, sql in tables.items() if "AUTOINCREMENT" not in sql] == []

        insert = text(
            text="INSERT INTO module (code, created_at, updated_at) "
            "VALUES (:code, '2026-12-24 08:00:00', '2026-12-24 08:00:00') RETURNING id"
        )
        first = int(connection.execute(statement=insert, parameters={"code": "m1"}).scalar_one())
        connection.execute(
            statement=text(text="DELETE FROM module WHERE id = :id"), parameters={"id": first}
        )
        second = int(connection.execute(statement=insert, parameters={"code": "m2"}).scalar_one())
    assert second > first


def test_a_transaction_that_reads_first_makes_others_wait_instead_of_failing(
    engine: Engine, data_dir: DataDir
) -> None:
    """Every transaction takes the write lock at its start (BEGIN IMMEDIATE, db/engine.py).
    Before, a request that read and then wrote failed with "database is locked" as soon as
    another connection (e.g. the job rendering scans) had written in between."""
    upgrade_database(data_dir=data_dir)
    insert = text(
        text="INSERT INTO module (code, name, created_at, updated_at) "
        "VALUES ('m1', 'start', '2026-12-24 08:00:00', '2026-12-24 08:00:00')"
    )
    with engine.begin() as connection:
        connection.execute(statement=insert)
    other_done = threading.Event()

    def other_writes() -> None:
        with engine.begin() as other:
            other.execute(statement=text(text="UPDATE module SET name = name || ', other'"))
        other_done.set()

    with engine.begin() as request:
        request.execute(statement=text(text="SELECT name FROM module")).all()
        thread = threading.Thread(target=other_writes)
        thread.start()
        assert not other_done.wait(timeout=0.3)  # it waits for the request
        request.execute(statement=text(text="UPDATE module SET name = name || ', request'"))
    thread.join(timeout=10)

    assert other_done.is_set()
    with engine.connect() as connection:
        name = connection.execute(statement=text(text="SELECT name FROM module")).scalar()
    assert name == "start, request, other"


def test_startup_migrates_and_holds_the_lock(settings: Settings) -> None:
    data_dir = DataDir(root=settings.data_dir)

    with TestClient(create_app(settings)):
        assert data_dir.lock_file.exists()
        assert current_revision(path=data_dir.database) is not None

    assert not data_dir.lock_file.exists()


def test_second_trace_on_the_same_data_refuses_to_start(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(create_app(settings)):
        # Both apps run in this one test process; the second pretends to be another process.
        monkeypatch.setattr(target=os, name="getpid", value=os.getppid)
        with pytest.raises(expected_exception=DataDirInUseError), TestClient(create_app(settings)):
            pass


def test_a_trace_that_lost_its_folder_writes_nothing_and_stops(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The computer slept, and another TRACE has taken over."""
    stopped: list[str] = []
    monkeypatch.setattr(target=main, name="_stop_trace", value=lambda: stopped.append("yes"))
    data_dir = DataDir(root=settings.data_dir)
    module = {"code": "m1", "name": "from the old one"}
    with TestClient(create_app(settings)) as client:
        owner: str = data_dir.lock_file.read_text()
        data_dir.lock_file.write_text(owner.replace('"token": "', '"token": "another'))
        now: float = time.time()
        with monkeypatch.context() as later:
            later.setattr(target=time, name="time", value=lambda: now + 3600)
            with pytest.raises(expected_exception=DataDirNotHeldError):
                client.post("/api/modules", json=module)
        with pytest.raises(expected_exception=DataDirNotHeldError):
            client.get("/api/modules")
        assert stopped == ["yes"]
    assert data_dir.lock_file.exists()  # the other one's
    with closing(sqlite3.connect(data_dir.database)) as connection:
        assert connection.execute("SELECT count(*) FROM module").fetchone() == (0,)


def test_a_transaction_open_while_the_folder_is_lost_isnt_committed(data_dir: DataDir) -> None:
    held: list[bool] = [True]

    def check() -> None:
        if not held[0]:
            raise DataDirNotHeldError("lost")

    engine: Engine = create_db_engine(path=data_dir.database, check=check)

    def write() -> None:
        with engine.begin() as connection:
            connection.execute(statement=text(text="CREATE TABLE note (text TEXT)"))
            held[0] = False

    with pytest.raises(expected_exception=DataDirNotHeldError):
        write()
    held[0] = True
    assert inspect(subject=engine).get_table_names() == []
    engine.dispose()


NOW = "'2026-12-01 10:00:00'"
ROWS_AT_0010: tuple[str, ...] = (  # one exam with everything that refers to it, as of 0010
    f"INSERT INTO module (code, name, created_at, updated_at) VALUES ('m1', 'M', {NOW}, {NOW})",
    f"INSERT INTO school_class (name, created_at, updated_at) VALUES ('K', {NOW}, {NOW})",
    "INSERT INTO course (class_id, module_id, term, created_at, updated_at)"
    f" VALUES (1, 1, '2026/27', {NOW}, {NOW})",
    "INSERT INTO exam (course_id, title, exam_date, language, exam_code, mode, status,"
    " settings, grade_scale, created_at, updated_at)"
    f" VALUES (1, 'T', '2027-01-01', 'de', 'X-01', 'class', 'setup', '{{}}', '{{}}', {NOW}, {NOW})",
    "INSERT INTO exam_form (exam_id, kind, marker_code, created_at, updated_at)"
    f" VALUES (1, 'class', 'X-01', {NOW}, {NOW})",
    "INSERT INTO exercise (form_id, position, label, task, max_points, point_step,"
    f" sample_solution, created_at, updated_at) VALUES (1, 1, '1', 't', 4, 0.5, 's', {NOW}, {NOW})",
    "INSERT INTO rubric_version (exercise_id, version, rubric, origin, created_at, updated_at)"
    f" VALUES (1, 1, '{{}}', 'structured', {NOW}, {NOW})",
    "INSERT INTO figure (exercise_id, name, sha256, media_type, width, height, pixel_ratio,"
    " origin, created_at, updated_at)"
    f" VALUES (1, 'f', 'abc', 'image/png', 1, 1, 1, 'upload', {NOW}, {NOW})",
    "INSERT INTO audit_event (created_at, entity_type, entity_id, action, payload, class_id,"
    f" exam_id) VALUES ({NOW}, 'exam', 1, 'created', '{{}}', 1, 1)",
)
TABLES: tuple[str, ...] = (
    "exam",
    "exam_form",
    "exercise",
    "rubric_version",
    "figure",
    "audit_event",
)


def row_counts(engine: Engine) -> dict[str, Any]:
    with engine.connect() as connection:
        return {
            table: connection.execute(statement=text(text=f"SELECT count(*) FROM {table}")).scalar()
            for table in TABLES
        }


def test_migrations_keep_the_rows_that_refer_to_a_rebuilt_table(
    engine: Engine, data_dir: DataDir
) -> None:
    """0011 rebuilds `exam` (batch mode). With foreign keys on, dropping the old table would
    first delete every form, exercise, rubric, figure and audit event of every exam."""
    migrating: Engine = create_db_engine(path=data_dir.database, foreign_keys=False)
    config = alembic_config()
    with migrating.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision="0010")
    migrating.dispose()
    with engine.begin() as connection:
        for row in ROWS_AT_0010:
            connection.execute(statement=text(text=row))
    before: dict[str, Any] = row_counts(engine)

    upgrade_database(data_dir=data_dir)

    assert before == dict.fromkeys(TABLES, 1)
    assert row_counts(engine) == before
    with engine.connect() as connection:  # 0033: an existing exam gets a random seed too
        seed: Any = connection.execute(text(text="SELECT review_seed FROM exam")).scalar()
    assert 0 < seed < 2**31


def test_migrations_refuse_a_connection_with_foreign_keys_on(engine: Engine) -> None:
    config = alembic_config()
    with engine.begin() as connection:  # the app's kind of connection
        config.attributes["connection"] = connection
        with pytest.raises(expected_exception=RuntimeError, match="foreign keys off"):
            command.upgrade(config, revision="head")


def test_the_foreign_key_check_finds_rows_whose_parent_is_missing(data_dir: DataDir) -> None:
    unchecked: Engine = create_db_engine(path=data_dir.database, foreign_keys=False)
    with unchecked.begin() as connection:
        connection.execute(statement=text(text="CREATE TABLE parent (id INTEGER PRIMARY KEY)"))
        connection.execute(
            statement=text(
                text="CREATE TABLE child (id INTEGER PRIMARY KEY,"
                " parent_id INTEGER REFERENCES parent (id))"
            )
        )
        connection.execute(statement=text(text="INSERT INTO child VALUES (1, 7)"))  # no parent 7

        with pytest.raises(expected_exception=ForeignKeyViolationError, match="child row 1"):
            check_foreign_keys(connection)
    unchecked.dispose()
