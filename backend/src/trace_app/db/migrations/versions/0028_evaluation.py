"""Evaluation exams and the teacher's own points (M9 step 1, spec §4.11).

`exam.is_evaluation`: a past exam the teacher graded by hand, to measure how well the AI
grades; it never produces reports. `reference_points`: the teacher's points per student and
exercise, imported from a CSV file. A student with such points can't be deleted
(`ON DELETE RESTRICT`, as for other exam data).

Revision 0028, after 0027, created 2026-12-28 20:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Rebuilt by batch mode either way: keep its AUTOINCREMENT (0014).
    with op.batch_alter_table(
        table_name="exam", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.add_column(
            column=sa.Column(
                "is_evaluation", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )

    op.create_table(
        "reference_points",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("points", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("points >= 0", name=op.f(name="ck_reference_points_points")),
        sa.ForeignKeyConstraint(
            columns=["exam_id"],
            refcolumns=["exam.id"],
            name=op.f(name="fk_reference_points_exam_id_exam"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_reference_points_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["student_id"],
            refcolumns=["student.id"],
            name=op.f(name="fk_reference_points_student_id_student"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_reference_points")),
        sa.UniqueConstraint(
            "exercise_id",
            "student_id",
            name=op.f(name="uq_reference_points_exercise_id_student_id"),
        ),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    with op.batch_alter_table(table_name="reference_points", schema=None) as batch_op:
        for column in ("exam_id", "exercise_id", "student_id"):
            batch_op.create_index(
                index_name=batch_op.f(name=f"ix_reference_points_{column}"),
                columns=[column],
                unique=False,
            )


def downgrade() -> None:
    op.drop_table(table_name="reference_points")
    with op.batch_alter_table(
        table_name="exam", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_column(column_name="is_evaluation")
