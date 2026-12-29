"""Which release a report belongs to (M12 step 3b, spec §4.7): the class's is the first, a late
exam's its own, with its own deadline. Existing reports belong to the first.

Revision 0039, after 0038, created 2026-12-30 00:30.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN: SQLite keeps the table and its AUTOINCREMENT.
    op.add_column("report", sa.Column("release", sa.Integer(), server_default="1", nullable=False))


def downgrade() -> None:
    with op.batch_alter_table(
        "report", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_column("release")
