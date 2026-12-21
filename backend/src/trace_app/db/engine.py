"""Engine and sessions for TRACE's SQLite database."""

import sqlite3
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry


def create_db_engine(path: Path) -> Engine:
    engine: Engine = create_engine(url=f"sqlite:///{path}")
    event.listen(target=engine, identifier="connect", fn=_configure_connection)
    return engine


def _configure_connection(connection: sqlite3.Connection, _record: ConnectionPoolEntry) -> None:
    """Runs for every new connection."""
    cursor: sqlite3.Cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")  # SQLite ignores foreign keys unless told otherwise
    cursor.execute("PRAGMA journal_mode=WAL")  # reading works while the grading job writes
    cursor.close()
    # Proper transactions, also for schema changes: a failed migration rolls back completely.
    # (Python's default would commit each CREATE/ALTER TABLE on its own.) Must come after the
    # pragmas, which have no effect inside a transaction.
    connection.autocommit = False


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    # Objects stay readable after commit, e.g. to return them from an API route.
    return sessionmaker(bind=engine, expire_on_commit=False)
