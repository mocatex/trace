"""figures

Revision 0010, after 0009, created 2026-12-23 10:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "figure",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("media_type", sa.String(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("pixel_ratio", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "media_type IN ('image/png', 'image/jpeg', 'image/webp')",
            name=op.f(name="ck_figure_media_type"),
        ),
        sa.CheckConstraint(
            "origin IN ('upload', 'pasted', 'imported')", name=op.f(name="ck_figure_origin")
        ),
        sa.CheckConstraint("width > 0 AND height > 0", name=op.f(name="ck_figure_size")),
        sa.CheckConstraint("pixel_ratio IN (1, 2)", name=op.f(name="ck_figure_pixel_ratio")),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_figure_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_figure")),
        sa.UniqueConstraint("exercise_id", "name", name=op.f(name="uq_figure_exercise_id_name")),
    )
    with op.batch_alter_table(table_name="figure", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_figure_sha256"), columns=["sha256"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table(table_name="figure", schema=None) as batch_op:
        batch_op.drop_index(index_name=batch_op.f(name="ix_figure_sha256"))
    op.drop_table(table_name="figure")
