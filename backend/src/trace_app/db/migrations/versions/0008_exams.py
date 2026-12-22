"""Exams, their forms, exercises and rubric versions; settings; audit events per exam.

Revision 0008, after 0007, created 2026-12-22 11:09.

A trigger refuses every change to a confirmed rubric version. Adding the foreign key to
audit_event rebuilds that table (SQLite batch mode), which drops its trigger: it is created
again below.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AUDIT_TRIGGER = """
    CREATE TRIGGER audit_event_no_update BEFORE UPDATE ON audit_event
    BEGIN
        SELECT RAISE(ABORT, 'audit events are never changed');
    END
"""

RUBRIC_TRIGGER = """
    CREATE TRIGGER rubric_version_confirmed_no_update BEFORE UPDATE ON rubric_version
    WHEN OLD.confirmed_at IS NOT NULL
    BEGIN
        SELECT RAISE(ABORT, 'confirmed rubric versions are never changed');
    END
"""


def upgrade() -> None:
    op.create_table(
        "setting",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_setting")),
        sa.UniqueConstraint("key", name=op.f(name="uq_setting_key")),
    )
    op.create_table(
        "exam",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("exam_date", sa.Date(), nullable=False),
        sa.Column("language", sa.String(), nullable=False),
        sa.Column("exam_code", sa.String(), nullable=False),
        sa.Column("mode", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("grade_scale", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("language IN ('de', 'en')", name=op.f(name="ck_exam_language")),
        sa.CheckConstraint("mode IN ('class', 'variants')", name=op.f(name="ck_exam_mode")),
        sa.CheckConstraint(
            "status IN ('setup', 'ingest', 'grading', 'review', 'released', 'final')",
            name=op.f(name="ck_exam_status"),
        ),
        sa.ForeignKeyConstraint(
            columns=["course_id"],
            refcolumns=["course.id"],
            name=op.f(name="fk_exam_course_id_course"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_exam")),
        sa.UniqueConstraint("exam_code", name=op.f(name="uq_exam_exam_code")),
    )
    with op.batch_alter_table(table_name="exam", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_exam_course_id"), columns=["course_id"], unique=False
        )

    op.create_table(
        "exam_form",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=True),
        sa.Column("marker_code", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('class', 'variant')", name=op.f(name="ck_exam_form_kind")),
        sa.ForeignKeyConstraint(
            columns=["exam_id"],
            refcolumns=["exam.id"],
            name=op.f(name="fk_exam_form_exam_id_exam"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_exam_form")),
        sa.UniqueConstraint("exam_id", "label", name=op.f(name="uq_exam_form_exam_id_label")),
        sa.UniqueConstraint("marker_code", name=op.f(name="uq_exam_form_marker_code")),
    )
    op.create_table(
        "exercise",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("form_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("task", sa.String(), nullable=False),
        sa.Column("max_points", sa.Float(), nullable=False),
        sa.Column("point_step", sa.Float(), nullable=False),
        sa.Column("sample_solution", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("max_points > 0", name=op.f(name="ck_exercise_max_points")),
        sa.CheckConstraint("point_step > 0", name=op.f(name="ck_exercise_point_step")),
        sa.ForeignKeyConstraint(
            columns=["form_id"],
            refcolumns=["exam_form.id"],
            name=op.f(name="fk_exercise_form_id_exam_form"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_exercise")),
        sa.UniqueConstraint("form_id", "label", name=op.f(name="uq_exercise_form_id_label")),
    )
    op.create_table(
        "rubric_version",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("rubric", sa.JSON(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "origin IN ('structured', 'drafted_from_text', 'imported')",
            name=op.f(name="ck_rubric_version_origin"),
        ),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_rubric_version_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_rubric_version")),
        sa.UniqueConstraint(
            "exercise_id", "version", name=op.f(name="uq_rubric_version_exercise_id_version")
        ),
    )
    with op.batch_alter_table(table_name="rubric_version", schema=None) as batch_op:
        batch_op.create_index(
            index_name="uq_rubric_version_one_draft",  # at most one draft per exercise
            columns=["exercise_id"],
            unique=True,
            sqlite_where=sa.text("confirmed_at IS NULL"),
        )
    op.execute(sqltext=RUBRIC_TRIGGER)

    with op.batch_alter_table(table_name="audit_event", schema=None) as batch_op:
        batch_op.add_column(sa.Column("exam_id", sa.Integer(), nullable=True))
        batch_op.create_index(
            index_name=batch_op.f(name="ix_audit_event_exam_id"), columns=["exam_id"], unique=False
        )
        batch_op.create_foreign_key(
            constraint_name=batch_op.f(name="fk_audit_event_exam_id_exam"),
            referent_table="exam",
            local_cols=["exam_id"],
            remote_cols=["id"],
            ondelete="CASCADE",
        )
    op.execute(sqltext=AUDIT_TRIGGER)


def downgrade() -> None:
    with op.batch_alter_table(table_name="audit_event", schema=None) as batch_op:
        batch_op.drop_constraint(
            constraint_name=batch_op.f(name="fk_audit_event_exam_id_exam"), type_="foreignkey"
        )
        batch_op.drop_index(index_name=batch_op.f(name="ix_audit_event_exam_id"))
        batch_op.drop_column(column_name="exam_id")
    op.execute(sqltext=AUDIT_TRIGGER)

    op.execute(sqltext="DROP TRIGGER rubric_version_confirmed_no_update")
    with op.batch_alter_table(table_name="rubric_version", schema=None) as batch_op:
        batch_op.drop_index(index_name="uq_rubric_version_one_draft")
    op.drop_table(table_name="rubric_version")
    op.drop_table(table_name="exercise")
    op.drop_table(table_name="exam_form")
    with op.batch_alter_table(table_name="exam", schema=None) as batch_op:
        batch_op.drop_index(index_name=batch_op.f(name="ix_exam_course_id"))
    op.drop_table(table_name="exam")
    op.drop_table(table_name="setting")
