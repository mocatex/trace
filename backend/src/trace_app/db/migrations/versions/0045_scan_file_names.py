"""Scans keep their names on disk (M15 step 3): `upload.file_name`.

The files themselves are renamed right after, by `name_stored_scans` (services/scans.py), which
also fills the column.

Revision 0045, after 0044, created 2026-12-30.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0045"
down_revision: str | None = "0044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("upload", sa.Column("file_name", sa.String(), nullable=True))


def downgrade() -> None:
    op.execute("ALTER TABLE upload DROP COLUMN file_name")
