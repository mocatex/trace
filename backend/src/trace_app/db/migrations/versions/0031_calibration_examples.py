"""Calibration examples (M10 step 2, spec §4.5): answers the teacher grades by hand before
the run, given to every grading call of their exercise as worked examples.

Revision 0031, after 0030, created 2026-12-29 14:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "calibration_example",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=False),
        sa.Column("answer_sheet_id", sa.Integer(), nullable=False),
        sa.Column("rubric_version_id", sa.Integer(), nullable=True),
        sa.Column("breakdown", sa.JSON(), nullable=False),
        sa.Column("comment", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            columns=["answer_sheet_id"],
            refcolumns=["answer_sheet.id"],
            name=op.f(name="fk_calibration_example_answer_sheet_id_answer_sheet"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_calibration_example_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["rubric_version_id"],
            refcolumns=["rubric_version.id"],
            name=op.f(name="fk_calibration_example_rubric_version_id_rubric_version"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_calibration_example")),
        sa.UniqueConstraint(
            "answer_sheet_id", name=op.f(name="uq_calibration_example_answer_sheet_id")
        ),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    with op.batch_alter_table(table_name="calibration_example", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_calibration_example_exercise_id"),
            columns=["exercise_id"],
            unique=False,
        )


def downgrade() -> None:
    op.drop_table(table_name="calibration_example")
