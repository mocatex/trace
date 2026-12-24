"""ids of uploads, copies and pages are never used again (SQLite AUTOINCREMENT)

Without it, SQLite gives a new row the id of a deleted row that had the highest id. A deleted
upload's pages left their ids free, the next upload's pages got them, and the page strip kept
showing the old pictures: their addresses (/api/pages/<id>/thumbnail) hadn't changed.

Revision 0014, after 0013, created 2026-12-24 01:10.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES: tuple[str, ...] = ("upload", "submission", "page")
"""Parents first; the pages refer to both."""


def upgrade() -> None:
    # SQLite can't add AUTOINCREMENT to a table: each one is rebuilt with it (rows, keys,
    # checks and indexes as before; foreign keys are off while migrating, see env.py).
    for table in TABLES:
        with op.batch_alter_table(
            table_name=table, recreate="always", table_kwargs={"sqlite_autoincrement": True}
        ):
            pass


def downgrade() -> None:
    for table in reversed(TABLES):
        with op.batch_alter_table(
            table_name=table, recreate="always", table_kwargs={"sqlite_autoincrement": False}
        ):
            pass
