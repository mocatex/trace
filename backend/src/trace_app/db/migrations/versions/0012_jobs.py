"""jobs

Revision 0012, after 0011, created 2026-12-23 16:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("done", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("start_at", sa.DateTime(), nullable=True),
        sa.Column("end_at", sa.DateTime(), nullable=True),
        sa.Column("pause_reason", sa.String(), nullable=True),
        sa.Column("resume_after", sa.DateTime(), nullable=True),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "status IN ('scheduled', 'queued', 'running', 'pausing', 'paused', 'cancelling', "
            "'done', 'failed', 'cancelled')",
            name=op.f(name="ck_job_status"),
        ),
        sa.CheckConstraint(
            "pause_reason IN ('manual', 'end_time', 'usage_limit', 'missed_window')",
            name=op.f(name="ck_job_pause_reason"),
        ),
        sa.CheckConstraint(
            "done >= 0 AND (total IS NULL OR done <= total)", name=op.f(name="ck_job_progress")
        ),
        sa.ForeignKeyConstraint(
            columns=["exam_id"],
            refcolumns=["exam.id"],
            name=op.f(name="fk_job_exam_id_exam"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_job")),
    )
    with op.batch_alter_table(table_name="job", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_job_exam_id"), columns=["exam_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table(table_name="job", schema=None) as batch_op:
        batch_op.drop_index(index_name=batch_op.f(name="ix_job_exam_id"))
    op.drop_table(table_name="job")
