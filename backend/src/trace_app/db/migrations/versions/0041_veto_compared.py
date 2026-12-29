"""When the old points of a contested exercise were shown (M13 step 2, spec §4.8).

Revision 0041, after 0040, created 2026-12-29 18:30.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from trace_app.db.base import UTCDateTime

revision: str = "0041"
down_revision: str | None = "0040"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN: SQLite keeps the table and its AUTOINCREMENT.
    op.add_column("veto_item", sa.Column("compared_at", UTCDateTime(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table(
        "veto_item", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_column("compared_at")
