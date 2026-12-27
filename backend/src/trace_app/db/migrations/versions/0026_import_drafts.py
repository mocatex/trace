"""Pass 2 of the AI import of exercises (M8 step 5a.2, spec §4.1).

`exercise.ai_draft`: the state of pass 2 for an imported exercise (waiting, done, failed);
`exercise.solution_by_ai`: the AI wrote its sample solution. `exercise_import.draft_job_id`: the
job of pass 2. `exercise_note`: what the AI found in a given task, solution or marking scheme,
with a fix to apply or dismiss. `llm_call.purpose` may be "exam_import_draft" (pass 2's calls).

Revision 0026, after 0025, created 2026-12-28 10:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PURPOSES_BEFORE: str = "'grade', 'cohort', 'rubric_draft', 'exam_import', 'evaluation'"
PURPOSES: str = (
    "'grade', 'cohort', 'rubric_draft', 'exam_import', 'exam_import_draft', 'evaluation'"
)
NO_UPDATE: str = """
    CREATE TRIGGER llm_call_no_update BEFORE UPDATE ON llm_call
    BEGIN
        SELECT RAISE(ABORT, 'AI calls are never changed');
    END
"""


def upgrade() -> None:
    # Rebuilt (a check constraint or foreign key can't be added otherwise), keeping their
    # AUTOINCREMENT (0014).
    with op.batch_alter_table(
        table_name="exercise", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.add_column(column=sa.Column("ai_draft", sa.String(), nullable=True))
        batch_op.add_column(
            column=sa.Column(
                "solution_by_ai", sa.Boolean(), nullable=False, server_default=sa.text("0")
            )
        )
        batch_op.create_check_constraint(
            constraint_name=op.f(name="ck_exercise_ai_draft"),
            condition="ai_draft IN ('waiting', 'done', 'failed')",
        )
    with op.batch_alter_table(
        table_name="exercise_import",
        recreate="always",
        table_kwargs={"sqlite_autoincrement": True},
    ) as batch_op:
        batch_op.add_column(column=sa.Column("draft_job_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            constraint_name=op.f(name="fk_exercise_import_draft_job_id_job"),
            referent_table="job",
            local_cols=["draft_job_id"],
            remote_cols=["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            index_name=batch_op.f(name="ix_exercise_import_draft_job_id"),
            columns=["draft_job_id"],
            unique=False,
        )

    op.create_table(
        "exercise_note",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=False),
        sa.Column("about", sa.String(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("fix", sa.JSON(), nullable=True),
        sa.Column("resolution", sa.String(), nullable=True),
        sa.Column("previous", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "about IN ('task', 'solution', 'rubric')", name=op.f(name="ck_exercise_note_about")
        ),
        sa.CheckConstraint(
            "resolution IN ('applied', 'dismissed')",
            name=op.f(name="ck_exercise_note_resolution"),
        ),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_exercise_note_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_exercise_note")),
        sqlite_autoincrement=True,
    )
    with op.batch_alter_table(table_name="exercise_note", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_exercise_note_exercise_id"),
            columns=["exercise_id"],
            unique=False,
        )

    _llm_call_purposes(PURPOSES)


def downgrade() -> None:
    op.execute(sqltext="DELETE FROM llm_call WHERE purpose = 'exam_import_draft'")
    _llm_call_purposes(PURPOSES_BEFORE)
    op.drop_table(table_name="exercise_note")
    with op.batch_alter_table(
        table_name="exercise_import",
        recreate="always",
        table_kwargs={"sqlite_autoincrement": True},
    ) as batch_op:
        batch_op.drop_index(index_name=batch_op.f(name="ix_exercise_import_draft_job_id"))
        batch_op.drop_constraint(
            constraint_name=op.f(name="fk_exercise_import_draft_job_id_job"), type_="foreignkey"
        )
        batch_op.drop_column(column_name="draft_job_id")
    with op.batch_alter_table(
        table_name="exercise", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_constraint(constraint_name=op.f(name="ck_exercise_ai_draft"), type_="check")
        batch_op.drop_column(column_name="solution_by_ai")
        batch_op.drop_column(column_name="ai_draft")


def _llm_call_purposes(purposes: str) -> None:
    """Rebuilt for the new check; the trigger that keeps calls unchanged (0023) goes with the
    old table and is made again."""
    with op.batch_alter_table(
        table_name="llm_call", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_constraint(constraint_name=op.f(name="ck_llm_call_purpose"), type_="check")
        batch_op.create_check_constraint(
            constraint_name=op.f(name="ck_llm_call_purpose"), condition=f"purpose IN ({purposes})"
        )
    op.execute(sqltext=NO_UPDATE)
