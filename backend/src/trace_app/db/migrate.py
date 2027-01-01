"""Brings the database to the newest schema at startup, with a backup copy first."""

import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from trace_app.db.engine import create_db_engine
from trace_app.start_errors import StartError
from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import flush_and_rename, partial_path

logger: logging.Logger = logging.getLogger(name=__name__)

MIGRATIONS_DIR: Path = Path(__file__).parent / "migrations"


class DatabaseTooNewError(StartError):
    """The database was migrated by a newer TRACE version than this one."""

    code: ClassVar[str] = "database_too_new"

    def __init__(self, revision: str) -> None:
        super().__init__(
            f"The database is at revision {revision}, which this TRACE version doesn't know. "
            "A newer TRACE version has used it: start that version, or restore a copy from "
            "before that (in the folder backups)."
        )


class BackupError(StartError):
    """The database couldn't be copied, so it wasn't migrated."""

    code: ClassVar[str] = "backup_failed"

    def __init__(self, reason: str) -> None:
        super().__init__(
            f"The database couldn't be copied before the update, so nothing was changed: {reason}"
        )


def alembic_config() -> Config:
    config = Config()
    config.set_main_option(name="script_location", value=str(object=MIGRATIONS_DIR))
    return config


def upgrade_database(data_dir: DataDir) -> str | None:
    """Run all pending migrations. Returns the database's revision afterwards.

    Through a connection of its own, with foreign keys off (see migrations/env.py): every
    foreign key is checked before the commit instead.
    """
    engine: Engine = create_db_engine(path=data_dir.database, foreign_keys=False)
    try:
        return _upgrade(engine, data_dir)
    finally:
        engine.dispose()  # closes its connections: the app's own keep foreign keys on


def _upgrade(engine: Engine, data_dir: DataDir) -> str | None:
    config: Config = alembic_config()
    script: ScriptDirectory = ScriptDirectory.from_config(config)
    head: str | None = script.get_current_head()
    existed: bool = data_dir.database.exists()  # before the first connection creates it
    with engine.connect() as connection:
        current: str | None = MigrationContext.configure(connection).get_current_revision()
    if current == head:
        _keep_backups(data_dir)  # usually none: TRACE ended right after a migration
        return current
    if current is not None and current not in {r.revision for r in script.walk_revisions()}:
        raise DatabaseTooNewError(revision=current)  # before the backup: nothing to migrate

    if existed:
        _back_up(data_dir, revision=current or "base")

    logger.info("Migrating the database from %s to %s", current or "empty", head)
    with engine.begin() as connection:  # one transaction: all migrations or none
        config.attributes["connection"] = connection
        command.upgrade(config, revision="head")
    _keep_backups(data_dir)
    return head


def _back_up(data_dir: DataDir, revision: str) -> None:
    """A checked copy of the database as it is now. It replaces the one of an attempt that
    failed: a migration works completely or changes nothing, and since then an older TRACE may
    have added to the database. Earlier migrations' copies stay."""
    backup: Path = data_dir.new_database_backup(revision)
    partial: Path = partial_path(backup)
    try:
        backup.parent.mkdir(exist_ok=True)
        # What a crash left; SQLite would take an old journal for the new copy's.
        for leftover in backup.parent.glob(f"{partial.name}*"):
            leftover.unlink()
        _copy_database(source=data_dir.database, target=partial)
        _check_copy(partial)
        flush_and_rename(partial, backup)
    except (OSError, sqlite3.Error) as error:
        raise BackupError(str(error)) from error
    logger.info("Backed up the database to %s", backup.name)


def _keep_backups(data_dir: DataDir) -> None:
    """The migration worked: its backup gets its final name, with the time it was made."""
    for backup in list(data_dir.backups.glob(data_dir.new_database_backup("*").name)):
        revision: str = backup.name.removeprefix("db.sqlite.bak-").removesuffix("-new")
        made_at = datetime.fromtimestamp(backup.stat().st_mtime, tz=UTC)
        backup.rename(data_dir.database_backup(revision, made_at))


def _copy_database(source: Path, target: Path) -> None:
    """SQLite's own backup, which also includes changes still in the WAL file."""
    with (
        closing(thing=sqlite3.connect(database=source)) as src,
        closing(thing=sqlite3.connect(database=target)) as dst,
    ):
        src.backup(target=dst)


def _check_copy(path: Path) -> None:
    """sqlite3.DatabaseError if the copy is damaged. Opened as a file nobody changes, so SQLite
    puts no files of its own beside it."""
    with closing(
        thing=sqlite3.connect(database=f"{path.absolute().as_uri()}?immutable=1", uri=True)
    ) as copy:
        found: str = str(copy.execute("PRAGMA quick_check").fetchone()[0])
    if found != "ok":
        raise sqlite3.DatabaseError(f"the copy is damaged ({found})")
