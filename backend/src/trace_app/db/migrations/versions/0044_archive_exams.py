"""Single exams can be archived (M14 step 2, spec §4.12): `exam.archived_at`.

Revision 0044, after 0043, created 2026-12-30.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("exam", sa.Column("archived_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.execute("ALTER TABLE exam DROP COLUMN archived_at")
