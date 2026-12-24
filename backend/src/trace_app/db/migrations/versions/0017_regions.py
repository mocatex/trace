"""regions: where the answers are on a copy's pages, and what is hidden from the AI

Template regions belong to a form; a copy's own region replaces a template region for that
copy or adds one.

Revision 0017, after 0016, created 2026-12-24 16:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "region",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("form_id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=True),
        sa.Column("replaces_id", sa.Integer(), nullable=True),
        sa.Column("exercise_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("x", sa.Float(), nullable=False),
        sa.Column("y", sa.Float(), nullable=False),
        sa.Column("width", sa.Float(), nullable=False),
        sa.Column("height", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('answer', 'mask')", name=op.f(name="ck_region_kind")),
        sa.CheckConstraint(
            "(kind = 'answer') = (exercise_id IS NOT NULL)",
            name=op.f(name="ck_region_exercise_for_answers_only"),
        ),
        sa.CheckConstraint(
            "replaces_id IS NULL OR submission_id IS NOT NULL",
            name=op.f(name="ck_region_replaces_for_copies_only"),
        ),
        sa.CheckConstraint("page >= 1", name=op.f(name="ck_region_page")),
        sa.CheckConstraint(
            "x >= 0 AND y >= 0 AND width > 0 AND height > 0"
            " AND x + width <= 1.000001 AND y + height <= 1.000001",
            name=op.f(name="ck_region_on_the_page"),
        ),
        sa.ForeignKeyConstraint(
            columns=["form_id"],
            refcolumns=["exam_form.id"],
            name=op.f(name="fk_region_form_id_exam_form"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["submission_id"],
            refcolumns=["submission.id"],
            name=op.f(name="fk_region_submission_id_submission"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["replaces_id"],
            refcolumns=["region.id"],
            name=op.f(name="fk_region_replaces_id_region"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_region_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_region")),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    with op.batch_alter_table(table_name="region", schema=None) as batch_op:
        for column in ("form_id", "submission_id", "replaces_id", "exercise_id"):
            batch_op.create_index(
                index_name=batch_op.f(name=f"ix_region_{column}"), columns=[column], unique=False
            )
        batch_op.create_index(
            index_name="uq_region_one_replacement",
            columns=["submission_id", "replaces_id"],
            unique=True,
            sqlite_where=sa.text("replaces_id IS NOT NULL"),
        )


def downgrade() -> None:
    op.drop_table(table_name="region")
