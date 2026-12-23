"""scans: uploads, copies and pages; pages per copy on the exam

Revision 0013, after 0012, created 2026-12-23 18:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table(table_name="exam", schema=None) as batch_op:
        batch_op.add_column(sa.Column("pages_per_copy", sa.Integer(), nullable=True))

    op.create_table(
        "upload",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("form_id", sa.Integer(), nullable=True),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("original_name", sa.String(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.Column("split_method", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('stack', 'per_student')", name=op.f(name="ck_upload_kind")),
        sa.CheckConstraint(
            "split_method IN ('first_pages', 'page_count', 'file')",
            name=op.f(name="ck_upload_split_method"),
        ),
        sa.CheckConstraint("page_count > 0", name=op.f(name="ck_upload_page_count")),
        sa.ForeignKeyConstraint(
            columns=["exam_id"],
            refcolumns=["exam.id"],
            name=op.f(name="fk_upload_exam_id_exam"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["form_id"],
            refcolumns=["exam_form.id"],
            name=op.f(name="fk_upload_form_id_exam_form"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            columns=["job_id"],
            refcolumns=["job.id"],
            name=op.f(name="fk_upload_job_id_job"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_upload")),
    )
    with op.batch_alter_table(table_name="upload", schema=None) as batch_op:
        for column in ("exam_id", "form_id", "job_id"):
            batch_op.create_index(
                index_name=batch_op.f(name=f"ix_upload_{column}"), columns=[column], unique=False
            )

    op.create_table(
        "submission",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("form_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            columns=["exam_id"],
            refcolumns=["exam.id"],
            name=op.f(name="fk_submission_exam_id_exam"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["form_id"],
            refcolumns=["exam_form.id"],
            name=op.f(name="fk_submission_form_id_exam_form"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_submission")),
    )
    with op.batch_alter_table(table_name="submission", schema=None) as batch_op:
        for column in ("exam_id", "form_id"):
            batch_op.create_index(
                index_name=batch_op.f(name=f"ix_submission_{column}"),
                columns=[column],
                unique=False,
            )

    op.create_table(
        "page",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("upload_id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=True),
        sa.Column("source_index", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("rotation", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("empty", sa.Boolean(), nullable=False),
        sa.Column("set_aside", sa.Boolean(), nullable=False),
        sa.Column("auto_rotated", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("rotation IN (0, 90, 180, 270)", name=op.f(name="ck_page_rotation")),
        sa.CheckConstraint("source_index >= 0", name=op.f(name="ck_page_source_index")),
        sa.ForeignKeyConstraint(
            columns=["exam_id"],
            refcolumns=["exam.id"],
            name=op.f(name="fk_page_exam_id_exam"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["upload_id"],
            refcolumns=["upload.id"],
            name=op.f(name="fk_page_upload_id_upload"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["submission_id"],
            refcolumns=["submission.id"],
            name=op.f(name="fk_page_submission_id_submission"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_page")),
    )
    with op.batch_alter_table(table_name="page", schema=None) as batch_op:
        for column in ("exam_id", "upload_id", "submission_id"):
            batch_op.create_index(
                index_name=batch_op.f(name=f"ix_page_{column}"), columns=[column], unique=False
            )


def downgrade() -> None:
    for table, columns in (
        ("page", ("exam_id", "upload_id", "submission_id")),
        ("submission", ("exam_id", "form_id")),
        ("upload", ("exam_id", "form_id", "job_id")),
    ):
        with op.batch_alter_table(table_name=table, schema=None) as batch_op:
            for column in columns:
                batch_op.drop_index(index_name=batch_op.f(name=f"ix_{table}_{column}"))
        op.drop_table(table_name=table)
    with op.batch_alter_table(table_name="exam", schema=None) as batch_op:
        batch_op.drop_column(column_name="pages_per_copy")
