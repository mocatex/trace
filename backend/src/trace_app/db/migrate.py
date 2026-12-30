"""Brings the database to the newest schema at startup, with a backup copy first."""

import logging
import sqlite3
from contextlib import closing
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

from trace_app.db.engine import create_db_engine
from trace_app.storage.data_dir import DataDir

logger: logging.Logger = logging.getLogger(name=__name__)

MIGRATIONS_DIR: Path = Path(__file__).parent / "migrations"


class DatabaseTooNewError(RuntimeError):
    """The database was migrated by a newer TRACE version than this one."""

    def __init__(self, revision: str) -> None:
        super().__init__(
            f"The database is at revision {revision}, which this TRACE version doesn't know. "
            "A newer TRACE version has used it: start that version, or restore a backup "
            "(db.sqlite.bak-<revision>) from before that."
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
        return current
    if current is not None and current not in {r.revision for r in script.walk_revisions()}:
        raise DatabaseTooNewError(revision=current)  # before the backup: nothing to migrate

    if existed:
        backup: Path = data_dir.database_backup(revision=current or "base")
        if backup.exists():  # an earlier attempt failed: keep the first, untouched copy
            logger.info("Backup %s exists already, keeping it", backup.name)
        else:
            backup.parent.mkdir(exist_ok=True)
            _copy_database(source=data_dir.database, target=backup)
            logger.info("Backed up the database to %s", backup.name)

    logger.info("Migrating the database from %s to %s", current or "empty", head)
    with engine.begin() as connection:  # one transaction: all migrations or none
        config.attributes["connection"] = connection
        command.upgrade(config, revision="head")
    return head


def _copy_database(source: Path, target: Path) -> None:
    """SQLite's own backup, which also includes changes still in the WAL file."""
    with (
        closing(thing=sqlite3.connect(database=source)) as src,
        closing(thing=sqlite3.connect(database=target)) as dst,
    ):
        src.backup(target=dst)
