"""How much an exam counts for the module mark (M13 step 5, spec §4.9): `exam.weight`.

Revision 0042, after 0041, created 2026-12-29 23:30.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from trace_app.db.base import PointsType

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN: SQLite keeps the table and its AUTOINCREMENT.
    op.add_column(
        "exam",
        sa.Column(
            "weight",
            PointsType(),
            sa.CheckConstraint("weight >= 0", name=op.f("ck_exam_weight")),
            server_default="1",
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.execute("ALTER TABLE exam DROP COLUMN weight")
