"""Where students hand their veto file in, as the teacher words it (M12 step 2):
`exam.hand_in_hint`; empty: the default text.

Revision 0037, after 0036, created 2026-12-29 23:30.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN: SQLite keeps the table and its AUTOINCREMENT.
    op.add_column("exam", sa.Column("hand_in_hint", sa.String(), server_default="", nullable=False))


def downgrade() -> None:
    op.drop_column("exam", "hand_in_hint")
