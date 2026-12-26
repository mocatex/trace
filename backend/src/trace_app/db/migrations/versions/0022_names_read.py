"""The name reader's readings, and copies whose student it filled in (M6, Students step).

`name_reading`: the best guesses for each copy's name, read on this computer (never by the
AI), with the version of the picture they were read from. `submission.student_by_reader`: the
student was filled in by the reader as a sure match (shown with a mark until the teacher
changes it).

Revision 0022, after 0021, created 2026-12-26 20:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ALTER TABLE: batch mode would rebuild the table here, and a rebuilt table loses
    # its AUTOINCREMENT (0014) unless it is passed again, as in downgrade().
    op.add_column(
        table_name="submission",
        column=sa.Column(
            "student_by_reader", sa.Boolean(), nullable=False, server_default=sa.text("0")
        ),
    )
    op.create_table(
        "name_reading",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("guesses", sa.JSON(), nullable=False),
        sa.Column("offered", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            columns=["submission_id"],
            refcolumns=["submission.id"],
            name=op.f(name="fk_name_reading_submission_id_submission"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_name_reading")),
        sa.UniqueConstraint("submission_id", name=op.f(name="uq_name_reading_submission_id")),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )


def downgrade() -> None:
    op.drop_table(table_name="name_reading")
    with op.batch_alter_table(
        table_name="submission", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_column(column_name="student_by_reader")
