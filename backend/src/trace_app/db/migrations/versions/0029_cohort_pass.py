"""The cohort pass (M10 step 1, spec §4.5): one AI call per exercise that sees every answer's
pass-1 result and returns observations and consistency warnings; it never changes points.

`cohort_pass`: one exercise's pass, with the AI grades it saw (it's current while they are the
current ones) and how it went. `cohort_observation`: what it found, with the pseudonyms it
names; acknowledged by the teacher in the review (M11).

Revision 0029, after 0028, created 2026-12-28 22:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cohort_pass",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=False),
        sa.Column("llm_call_id", sa.Integer(), nullable=True),
        sa.Column("grade_ids", sa.JSON(), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('done', 'failed')", name=op.f(name="ck_cohort_pass_outcome")
        ),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_cohort_pass_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["llm_call_id"],
            refcolumns=["llm_call.id"],
            name=op.f(name="fk_cohort_pass_llm_call_id_llm_call"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_cohort_pass")),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    with op.batch_alter_table(table_name="cohort_pass", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_cohort_pass_exercise_id"),
            columns=["exercise_id"],
            unique=False,
        )

    op.create_table(
        "cohort_observation",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("cohort_pass_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("pseudonyms", sa.JSON(), nullable=False),
        sa.Column("acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "type IN ('common_mistake', 'ambiguous_question', 'rubric_gap', 'consistency')",
            name=op.f(name="ck_cohort_observation_type"),
        ),
        sa.ForeignKeyConstraint(
            columns=["cohort_pass_id"],
            refcolumns=["cohort_pass.id"],
            name=op.f(name="fk_cohort_observation_cohort_pass_id_cohort_pass"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_cohort_observation")),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table(table_name="cohort_observation", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_cohort_observation_cohort_pass_id"),
            columns=["cohort_pass_id"],
            unique=False,
        )


def downgrade() -> None:
    op.drop_table(table_name="cohort_observation")
    op.drop_table(table_name="cohort_pass")
