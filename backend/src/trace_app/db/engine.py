"""Engine and sessions for TRACE's SQLite database."""

import sqlite3
from pathlib import Path

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry


class ForeignKeyViolationError(RuntimeError):
    """Rows refer to rows that don't exist (found after a migration, which then rolls back)."""


def create_db_engine(path: Path, foreign_keys: bool = True) -> Engine:
    """`foreign_keys=False` only for migrations (db/migrate.py); everything else keeps them on."""

    def configure(connection: sqlite3.Connection, _record: ConnectionPoolEntry) -> None:
        """Runs for every new connection."""
        cursor: sqlite3.Cursor = connection.cursor()
        # SQLite ignores foreign keys unless told otherwise.
        cursor.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys else 'OFF'}")
        cursor.execute("PRAGMA journal_mode=WAL")  # reading works while the grading job writes
        cursor.close()
        # Proper transactions, also for schema changes: a failed migration rolls back
        # completely. (Python's default would commit each CREATE/ALTER TABLE on its own.) Must
        # come after the pragmas, which have no effect inside a transaction.
        connection.autocommit = False

    engine: Engine = create_engine(url=f"sqlite:///{path}")
    event.listen(target=engine, identifier="connect", fn=configure)
    return engine


def foreign_keys_on(connection: Connection) -> bool:
    value: object = connection.execute(statement=text(text="PRAGMA foreign_keys")).scalar()
    return value == 1


def check_foreign_keys(connection: Connection) -> None:
    """Every row's foreign keys point to existing rows; else ForeignKeyViolationError. Works
    with foreign keys off too: that's when it's needed."""
    problems = connection.execute(statement=text(text="PRAGMA foreign_key_check")).fetchall()
    if problems:
        table, row, parent, _ = problems[0]
        raise ForeignKeyViolationError(
            f"{len(problems)} rows refer to missing rows, e.g. {table} row {row} to {parent}"
        )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    # Objects stay readable after commit, e.g. to return them from an API route.
    return sessionmaker(bind=engine, expire_on_commit=False)
