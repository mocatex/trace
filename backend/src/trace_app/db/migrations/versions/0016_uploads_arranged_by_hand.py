"""upload.arranged_by_hand: the teacher changed its copies in the page strip

Changing the number of pages per copy splits stacks that were split by page count again;
those changed by hand keep their copies.

Revision 0016, after 0015, created 2026-12-24 11:30.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ALTER TABLE: batch mode would rebuild the table here, and a rebuilt table loses
    # its AUTOINCREMENT (0014) unless it is passed again, as in downgrade().
    op.add_column(
        table_name="upload",
        column=sa.Column(
            "arranged_by_hand", sa.Boolean(), nullable=False, server_default=sa.text("0")
        ),
    )


def downgrade() -> None:
    with op.batch_alter_table(
        table_name="upload", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_column(column_name="arranged_by_hand")
