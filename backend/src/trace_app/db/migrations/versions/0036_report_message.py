"""The teacher's message to the class in the student reports (M12 step 1): `exam.report_message`.

Revision 0036, after 0035, created 2026-12-29 22:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN: SQLite keeps the table and its AUTOINCREMENT.
    op.add_column(
        "exam", sa.Column("report_message", sa.String(), server_default="", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("exam", "report_message")
