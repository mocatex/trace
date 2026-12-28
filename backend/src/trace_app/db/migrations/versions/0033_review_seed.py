"""The seed of an exam's random review sample (M11 step 1, spec §4.6): stored, so the review
set can be computed again at any time. Existing exams each get their own random one.

Revision 0033, after 0032, created 2026-12-28 23:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN: SQLite keeps the table and its AUTOINCREMENT.
    op.add_column(
        "exam", sa.Column("review_seed", sa.Integer(), server_default="0", nullable=False)
    )
    op.execute("UPDATE exam SET review_seed = random() & 2147483647")


def downgrade() -> None:
    with op.batch_alter_table(
        "exam", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_column("review_seed")
