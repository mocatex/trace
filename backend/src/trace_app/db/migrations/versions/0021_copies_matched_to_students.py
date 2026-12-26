"""Copies matched to students, and students marked absent (M6, Students step).

`submission.student_id`: whose copy it is, each student at most once per exam (a partial
unique index, so any number of copies can be without a student). A student with a copy, or
marked absent, can't be deleted (`ON DELETE RESTRICT`, as for other exam data).

Revision 0021, after 0020, created 2026-12-26 18:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table(
        table_name="submission", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.add_column(column=sa.Column("student_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            constraint_name=op.f(name="fk_submission_student_id_student"),
            referent_table="student",
            local_cols=["student_id"],
            remote_cols=["id"],
            ondelete="RESTRICT",
        )
        batch_op.create_index(
            index_name=batch_op.f(name="ix_submission_student_id"),
            columns=["student_id"],
            unique=False,
        )
        batch_op.create_index(
            index_name="uq_submission_student",
            columns=["exam_id", "student_id"],
            unique=True,
            sqlite_where=sa.text("student_id IS NOT NULL"),
        )

    op.create_table(
        "absence",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            columns=["exam_id"],
            refcolumns=["exam.id"],
            name=op.f(name="fk_absence_exam_id_exam"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["student_id"],
            refcolumns=["student.id"],
            name=op.f(name="fk_absence_student_id_student"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_absence")),
        sa.UniqueConstraint(
            "exam_id", "student_id", name=op.f(name="uq_absence_exam_id_student_id")
        ),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    with op.batch_alter_table(table_name="absence", schema=None) as batch_op:
        for column in ("exam_id", "student_id"):
            batch_op.create_index(
                index_name=batch_op.f(name=f"ix_absence_{column}"), columns=[column], unique=False
            )


def downgrade() -> None:
    op.drop_table(table_name="absence")
    with op.batch_alter_table(
        table_name="submission", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_index(index_name="uq_submission_student")
        batch_op.drop_index(index_name=batch_op.f(name="ix_submission_student_id"))
        batch_op.drop_constraint(
            constraint_name=op.f(name="fk_submission_student_id_student"), type_="foreignkey"
        )
        batch_op.drop_column(column_name="student_id")
