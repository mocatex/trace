"""AI calls and AI grades (M7, the grading run).

`llm_call`: every request to the AI and what came back, stored as soon as it returns (the
request's texts in full, its pictures by checksum and size). `ai_grade`: each answer's result
of a run. Neither is ever changed (triggers below); a graded copy changed after going back to
the scans loses its grades, its calls stay.

Revision 0023, after 0022, created 2026-12-27 10:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NO_UPDATE = """
    CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table}
    BEGIN
        SELECT RAISE(ABORT, '{what} are never changed');
    END
"""


def upgrade() -> None:
    op.create_table(
        "llm_call",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=True),
        sa.Column("rubric_version_id", sa.Integer(), nullable=True),
        sa.Column("purpose", sa.String(), nullable=False),
        sa.Column("backend", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=True),
        sa.Column("prompt_version", sa.String(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("pseudonyms", sa.JSON(), nullable=False),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("response_raw", sa.String(), nullable=True),
        sa.Column("usage", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("error", sa.String(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "purpose IN ('grade', 'cohort', 'rubric_draft', 'exam_import', 'evaluation')",
            name=op.f(name="ck_llm_call_purpose"),
        ),
        sa.CheckConstraint(
            "status IN ('ok', 'invalid', 'error')", name=op.f(name="ck_llm_call_status")
        ),
        sa.CheckConstraint("attempt >= 1", name=op.f(name="ck_llm_call_attempt")),
        sa.ForeignKeyConstraint(
            columns=["exam_id"],
            refcolumns=["exam.id"],
            name=op.f(name="fk_llm_call_exam_id_exam"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_llm_call_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["rubric_version_id"],
            refcolumns=["rubric_version.id"],
            name=op.f(name="fk_llm_call_rubric_version_id_rubric_version"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_llm_call")),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    op.create_index(
        index_name=op.f(name="ix_llm_call_exam_id"),
        table_name="llm_call",
        columns=["exam_id"],
    )
    op.create_index(
        index_name=op.f(name="ix_llm_call_exercise_id"),
        table_name="llm_call",
        columns=["exercise_id"],
    )
    op.create_table(
        "ai_grade",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("answer_sheet_id", sa.Integer(), nullable=False),
        sa.Column("llm_call_id", sa.Integer(), nullable=True),
        sa.Column("rubric_version_id", sa.Integer(), nullable=False),
        sa.Column("input_version", sa.String(), nullable=False),
        sa.Column("run_index", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("points", sa.Float(), nullable=True),
        sa.Column("transcription", sa.String(), nullable=False),
        sa.Column("breakdown", sa.JSON(), nullable=False),
        sa.Column("feedback", sa.String(), nullable=False),
        sa.Column("flags", sa.JSON(), nullable=False),
        sa.Column("teacher_context", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "outcome IN ('graded', 'blank', 'failed')", name=op.f(name="ck_ai_grade_outcome")
        ),
        sa.CheckConstraint(
            "(outcome = 'failed') = (points IS NULL)",
            name=op.f(name="ck_ai_grade_points_unless_failed"),
        ),
        sa.CheckConstraint(
            "outcome != 'blank' OR (points = 0 AND llm_call_id IS NULL)",
            name=op.f(name="ck_ai_grade_blank"),
        ),
        sa.CheckConstraint(
            "outcome != 'graded' OR llm_call_id IS NOT NULL",
            name=op.f(name="ck_ai_grade_graded_by_call"),
        ),
        sa.CheckConstraint("run_index >= 1", name=op.f(name="ck_ai_grade_run_index")),
        sa.ForeignKeyConstraint(
            columns=["answer_sheet_id"],
            refcolumns=["answer_sheet.id"],
            name=op.f(name="fk_ai_grade_answer_sheet_id_answer_sheet"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["llm_call_id"],
            refcolumns=["llm_call.id"],
            name=op.f(name="fk_ai_grade_llm_call_id_llm_call"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["rubric_version_id"],
            refcolumns=["rubric_version.id"],
            name=op.f(name="fk_ai_grade_rubric_version_id_rubric_version"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_ai_grade")),
        sqlite_autoincrement=True,
    )
    op.create_index(
        index_name=op.f(name="ix_ai_grade_answer_sheet_id"),
        table_name="ai_grade",
        columns=["answer_sheet_id"],
    )
    op.create_index(
        index_name=op.f(name="ix_ai_grade_llm_call_id"),
        table_name="ai_grade",
        columns=["llm_call_id"],
    )
    op.execute(sqltext=NO_UPDATE.format(table="llm_call", what="AI calls"))
    op.execute(sqltext=NO_UPDATE.format(table="ai_grade", what="AI grades"))


def downgrade() -> None:
    op.execute(sqltext="DROP TRIGGER ai_grade_no_update")
    op.execute(sqltext="DROP TRIGGER llm_call_no_update")
    op.drop_table(table_name="ai_grade")  # its indexes go with it
    op.drop_table(table_name="llm_call")
