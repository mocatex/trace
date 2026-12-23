"""How Alembic connects for migrations.

TRACE migrates by itself at startup (`trace_app.db.migrate`) and passes its connection in.
Run from the command line (`uv run alembic ...` in backend/), Alembic uses the development
database in the data directory from the settings (data-dev/ unless TRACE_DATA_DIR is set).

Always with foreign keys off, then checked before the commit (SQLite's own recipe for schema
changes): batch mode rebuilds a table by dropping it, and with foreign keys on, dropping
`exam` would first delete every form, exercise and audit event of every exam
(`ON DELETE CASCADE`).
"""

from typing import Any, Literal

from alembic import context
from alembic.config import Config
from alembic.operations.ops import MigrationScript
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection
from sqlalchemy.types import TypeDecorator

import trace_app.db.models  # noqa: F401 -- registers every table on Base.metadata
from trace_app.config import Settings
from trace_app.db.base import Base
from trace_app.db.engine import check_foreign_keys, create_db_engine, foreign_keys_on
from trace_app.storage.data_dir import DataDir

config: Config = context.config


def number_and_skip_empty(
    context: MigrationContext,
    revision: Any,  # noqa: ANN401 -- Alembic passes a tuple of revision ids here
    directives: list[MigrationScript],
) -> None:
    """New migrations get the next number (0001, 0002, ...) instead of a random id;
    `--autogenerate` without any model change creates no file."""
    script = directives[0]
    if config.cmd_opts is not None and config.cmd_opts.autogenerate:
        upgrade_ops = script.upgrade_ops
        if upgrade_ops is not None and upgrade_ops.is_empty():
            directives.clear()
            print("No model changes, so no migration was created.")
            return
    head = ScriptDirectory.from_config(config).get_current_head()
    script.rev_id = f"{int(head) + 1:04d}" if head is not None else "0001"


def render_item(
    type_: str,
    obj: object,
    autogen_context: Any,  # noqa: ANN401 -- Alembic's AutogenContext
) -> str | Literal[False]:
    """Write TRACE's own column types as their plain SQLAlchemy type, so migration files
    never import app code (which may change later, while migrations must not)."""
    if type_ == "type" and isinstance(obj, TypeDecorator):
        return f"sa.{obj.impl_instance!r}"
    return False  # everything else: Alembic's default


def run_migrations(connection: Connection) -> None:
    if foreign_keys_on(connection):
        raise RuntimeError(
            "Migrations need a connection with foreign keys off: "
            "create_db_engine(..., foreign_keys=False)"
        )
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,  # SQLite can't alter columns; batch mode rebuilds the table
        transactional_ddl=True,  # true with our connections (db/engine.py): all or nothing
        process_revision_directives=number_and_skip_empty,
        render_item=render_item,
    )
    with context.begin_transaction():
        context.run_migrations()
        check_foreign_keys(connection)  # raises, so everything is rolled back


if context.is_offline_mode():
    raise SystemExit("TRACE's migrations run against a database only (no --sql mode).")

connection = config.attributes.get("connection")
if connection is not None:
    run_migrations(connection)
else:
    data_dir = DataDir(Settings().data_dir)
    data_dir.root.mkdir(parents=True, exist_ok=True)
    engine = create_db_engine(data_dir.database, foreign_keys=False)
    with engine.begin() as connection:
        run_migrations(connection)
    engine.dispose()
