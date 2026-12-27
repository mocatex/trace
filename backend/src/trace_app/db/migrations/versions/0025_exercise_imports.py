"""AI imports of exercises (M8 step 5a, spec §4.1).

`exercise_import`: one import of blank exam material into a form, with its files, its job and
what came of it. `exercise.import_id`: the import that created the exercise (removing the
import removes its exercises); `needs_check`: imported and not opened since; `points_by_ai`: no
points were printed, so the AI proposed them.

Revision 0025, after 0024, created 2026-12-27 23:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "exercise_import",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("form_id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column("found", sa.JSON(), nullable=False),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            columns=["form_id"],
            refcolumns=["exam_form.id"],
            name=op.f(name="fk_exercise_import_form_id_exam_form"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["job_id"],
            refcolumns=["job.id"],
            name=op.f(name="fk_exercise_import_job_id_job"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_exercise_import")),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    with op.batch_alter_table(table_name="exercise_import", schema=None) as batch_op:
        for column in ("form_id", "job_id"):
            batch_op.create_index(
                index_name=batch_op.f(name=f"ix_exercise_import_{column}"),
                columns=[column],
                unique=False,
            )

    # Rebuilt (a foreign key can't be added otherwise), keeping its AUTOINCREMENT (0014).
    with op.batch_alter_table(
        table_name="exercise", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.add_column(column=sa.Column("import_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            column=sa.Column(
                "needs_check", sa.Boolean(), nullable=False, server_default=sa.text("0")
            )
        )
        batch_op.add_column(
            column=sa.Column(
                "points_by_ai", sa.Boolean(), nullable=False, server_default=sa.text("0")
            )
        )
        batch_op.create_foreign_key(
            constraint_name=op.f(name="fk_exercise_import_id_exercise_import"),
            referent_table="exercise_import",
            local_cols=["import_id"],
            remote_cols=["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            index_name=batch_op.f(name="ix_exercise_import_id"), columns=["import_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table(
        table_name="exercise", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_index(index_name=batch_op.f(name="ix_exercise_import_id"))
        batch_op.drop_constraint(
            constraint_name=op.f(name="fk_exercise_import_id_exercise_import"), type_="foreignkey"
        )
        batch_op.drop_column(column_name="points_by_ai")
        batch_op.drop_column(column_name="needs_check")
        batch_op.drop_column(column_name="import_id")
    op.drop_table(table_name="exercise_import")
