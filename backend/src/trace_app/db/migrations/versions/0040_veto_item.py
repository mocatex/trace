"""The exercises students contest after the release (M13 step 1, spec §4.8): `veto_item`.

Revision 0040, after 0039, created 2026-12-29 17:30.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from trace_app.db.base import UTCDateTime

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "veto_item",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("filed_at", UTCDateTime(), nullable=False),
        sa.Column("late", sa.Boolean(), nullable=False),
        sa.Column("source_file", sa.String(), nullable=False),
        sa.Column("created_at", UTCDateTime(), nullable=False),
        sa.Column("updated_at", UTCDateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["exercise_id"],
            ["exercise.id"],
            name=op.f("fk_veto_item_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["submission.id"],
            name=op.f("fk_veto_item_submission_id_submission"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_veto_item")),
        sa.UniqueConstraint(
            "submission_id", "exercise_id", name=op.f("uq_veto_item_submission_id_exercise_id")
        ),
        sqlite_autoincrement=True,
    )
    op.create_index(op.f("ix_veto_item_exercise_id"), "veto_item", ["exercise_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_veto_item_exercise_id"), table_name="veto_item")
    op.drop_table("veto_item")
