"""The student reports of a released exam (M12 step 3a, spec §4.7): `report`.

Revision 0038, after 0037, created 2026-12-29 23:55.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from trace_app.db.base import UTCDateTime

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "report",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("token", sa.String(), nullable=False),
        sa.Column("file_name", sa.String(), nullable=False),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("file_deadline", sa.Date(), nullable=True),
        sa.Column("sent_at", UTCDateTime(), nullable=True),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('provisional', 'final')", name=op.f("ck_report_kind")),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["submission.id"],
            name=op.f("fk_report_submission_id_submission"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report")),
        sa.UniqueConstraint("submission_id", "kind", name=op.f("uq_report_submission_id_kind")),
        sa.UniqueConstraint("token", name=op.f("uq_report_token")),
        sqlite_autoincrement=True,
    )


def downgrade() -> None:
    op.drop_table("report")
