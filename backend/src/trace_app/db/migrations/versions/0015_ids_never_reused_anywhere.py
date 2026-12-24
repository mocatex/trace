"""ids are never used again in any table (SQLite AUTOINCREMENT), as for the scans in 0014

Without it, SQLite gives a new row the id of a deleted row that had the highest id. An audit
event keeps the id of what it is about, also after that is deleted (a student removed from
a class keeps their events there): a new student with the same id would seem to have them.

Revision 0015, after 0014, created 2026-12-24 02:10.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES: tuple[str, ...] = (
    "school_class",
    "student",
    "module",
    "course",
    "exam",
    "exam_form",
    "exercise",
    "rubric_version",
    "figure",
    "job",
    "setting",
    "audit_event",
)
"""Every table with an id except upload, submission and page (0014); parents first."""


def _rebuild(table: str, autoincrement: bool) -> None:
    """SQLite can't add AUTOINCREMENT to a table: it is rebuilt with it (rows, keys, checks
    and indexes as before; foreign keys are off while migrating, see env.py). Rebuilding
    drops the table's triggers (e.g. the one that keeps audit events unchanged): they are
    created again exactly as they were."""
    triggers: Sequence[str] = (
        op.get_bind()
        .execute(
            statement=sa.text(
                text="SELECT sql FROM sqlite_master WHERE type = 'trigger' AND tbl_name = :table"
            ),
            parameters={"table": table},
        )
        .scalars()
        .all()
    )
    with op.batch_alter_table(
        table_name=table, recreate="always", table_kwargs={"sqlite_autoincrement": autoincrement}
    ):
        pass
    for sql in triggers:
        op.execute(sqltext=sql)


def upgrade() -> None:
    for table in TABLES:
        _rebuild(table, autoincrement=True)


def downgrade() -> None:
    for table in reversed(TABLES):
        _rebuild(table, autoincrement=False)
