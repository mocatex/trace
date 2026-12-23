"""exercise title

Revision 0009, after 0008, created 2026-12-22 18:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table(table_name="exercise", schema=None) as batch_op:
        batch_op.add_column(sa.Column("title", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table(table_name="exercise", schema=None) as batch_op:
        batch_op.drop_column(column_name="title")
