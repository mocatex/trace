"""Engine and sessions for TRACE's SQLite database."""

import sqlite3
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.orm import ORMExecuteState, Session, sessionmaker, with_loader_criteria
from sqlalchemy.pool import ConnectionPoolEntry

from trace_app.db.base import Trashable


class ForeignKeyViolationError(RuntimeError):
    """Rows refer to rows that don't exist (found after a migration, which then rolls back)."""


BUSY_TIMEOUT_SECONDS: float = 30.0
"""How long a transaction waits for another one to finish before it gives up ("database is
locked"). Longer than any of TRACE's transactions, e.g. storing a large upload."""


def create_db_engine(
    path: Path,
    foreign_keys: bool = True,
    check: Callable[[], object] | None = None,
    read_only: bool = False,
) -> Engine:
    """`foreign_keys=False` only for migrations (db/migrate.py); everything else keeps them on.
    `check` runs at the start of every transaction and before every commit; if it raises, nothing
    is written (storage/lock.py: the data directory must still be this TRACE's).

    Every transaction that may write starts with BEGIN IMMEDIATE: it takes SQLite's write lock
    at once, and others wait for it (up to BUSY_TIMEOUT_SECONDS). With a plain BEGIN, a
    transaction that first reads and then writes failed at once with "database is locked"
    whenever another connection had written in between (e.g. the job rendering scans): SQLite
    can't let it write on top of what it read before, and doesn't wait in that case. Rails does
    the same for SQLite by default; Django offers it as `transaction_mode="IMMEDIATE"`.

    `read_only` is for requests that only read (api/deps.py): a plain BEGIN, which sees the
    database as it was at its first query and neither waits for a writer nor makes one wait.
    Writing fails, so the problem above can't come back.

    Transactions are TRACE's own (begun here, committed by SQLAlchemy), schema changes
    included: a failed migration rolls back completely.
    """

    def configure(connection: sqlite3.Connection, _record: ConnectionPoolEntry) -> None:
        """Runs for every new connection."""
        # Python's sqlite3 begins no transactions of its own: `begin` below does.
        connection.isolation_level = None
        cursor: sqlite3.Cursor = connection.cursor()
        # SQLite ignores foreign keys unless told otherwise. (Pragmas: outside a transaction.)
        cursor.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys else 'OFF'}")
        cursor.execute("PRAGMA journal_mode=WAL")  # reading works while the grading job writes
        if read_only:
            cursor.execute("PRAGMA query_only=ON")
        cursor.close()

    def begin(connection: Connection) -> None:
        if check is not None:
            check()
        connection.exec_driver_sql(statement="BEGIN" if read_only else "BEGIN IMMEDIATE")

    engine: Engine = create_engine(
        url=f"sqlite:///{path}", connect_args={"timeout": BUSY_TIMEOUT_SECONDS}
    )
    event.listen(target=engine, identifier="connect", fn=configure)
    event.listen(target=engine, identifier="begin", fn=begin)
    if check is not None:
        event.listen(target=engine, identifier="commit", fn=lambda _connection: check())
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
    factory: sessionmaker[Session] = sessionmaker(bind=engine, expire_on_commit=False)
    event.listen(target=factory, identifier="do_orm_execute", fn=hide_trash)
    return factory


def hide_trash(query: ORMExecuteState) -> None:
    """Every query, `session.get` included, leaves out classes, courses and exams in the trash:
    here once, so no list can forget it. A query run with `WITH_TRASH` finds them. Following
    an object's own links (e.g. `job.exam`) isn't limited."""
    if (
        query.is_select
        and not query.is_column_load
        and not query.is_relationship_load
        and not query.execution_options.get("with_trash", False)
    ):
        query.statement = query.statement.options(
            with_loader_criteria(
                Trashable,
                lambda row: row.trash_id.is_(None),
                include_aliases=True,
                propagate_to_loaders=False,
            )
        )


def end_transaction(session: Session) -> None:
    """Ends the session's transaction before slow work: cutting answer pictures, measuring
    ink, the name reader (and its download). A transaction holds SQLite's write lock from its
    first query on (BEGIN IMMEDIATE, `create_db_engine`), so meanwhile every other change
    and job would wait, and give up after BUSY_TIMEOUT_SECONDS. (In a GET request's reading
    session nobody waits, but its next query sees what changed.) Loaded objects stay usable
    (expire_on_commit=False); the next query begins a new transaction, which may see changes
    made meanwhile. Only for a session with nothing to write."""
    if session.new or session.dirty or session.deleted:
        raise RuntimeError("Unsaved changes: commit them before ending the transaction")
    session.commit()
