"""The teacher's review (M11 step 2, spec §4.6): `human_grade`, the teacher's own points for an
answer, and `review_item`, each answer approved or given own points. Neither is ever changed
(triggers below).

Revision 0034, after 0033, created 2026-12-29 10:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NO_UPDATE = """
    CREATE TRIGGER {table}_no_update BEFORE UPDATE ON {table}
    BEGIN
        SELECT RAISE(ABORT, '{what} are never changed');
    END
"""


def _parent(table: str, column: str, parent: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        columns=[column],
        refcolumns=[f"{parent}.id"],
        name=op.f(name=f"fk_{table}_{column}_{parent}"),
        ondelete="CASCADE",
    )


def _index(table: str, column: str) -> None:
    op.create_index(
        index_name=op.f(name=f"ix_{table}_{column}"), table_name=table, columns=[column]
    )


def upgrade() -> None:
    op.create_table(
        "human_grade",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("answer_sheet_id", sa.Integer(), nullable=False),
        sa.Column("ai_grade_id", sa.Integer(), nullable=False),
        sa.Column("rubric_version_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("points", sa.Float(), nullable=False),
        sa.Column("breakdown", sa.JSON(), nullable=False),
        sa.Column("feedback", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("note", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('review_override', 'veto_regrade')", name=op.f(name="ck_human_grade_kind")
        ),
        sa.CheckConstraint(
            "reason IN ('misread', 'too_strict', 'too_generous', 'rubric_unclear', 'other')",
            name=op.f(name="ck_human_grade_reason"),
        ),
        sa.CheckConstraint("points >= 0", name=op.f(name="ck_human_grade_points")),
        _parent("human_grade", "answer_sheet_id", "answer_sheet"),
        _parent("human_grade", "ai_grade_id", "ai_grade"),
        _parent("human_grade", "rubric_version_id", "rubric_version"),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_human_grade")),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    _index("human_grade", "answer_sheet_id")
    _index("human_grade", "ai_grade_id")
    op.create_table(
        "review_item",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("answer_sheet_id", sa.Integer(), nullable=False),
        sa.Column("ai_grade_id", sa.Integer(), nullable=False),
        sa.Column("human_grade_id", sa.Integer(), nullable=True),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("outcome", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "reason IN ('flag', 'consistency', 'sample')", name=op.f(name="ck_review_item_reason")
        ),
        sa.CheckConstraint(
            "outcome IN ('approved', 'overridden')", name=op.f(name="ck_review_item_outcome")
        ),
        sa.CheckConstraint(
            "(outcome = 'overridden') = (human_grade_id IS NOT NULL)",
            name=op.f(name="ck_review_item_own"),
        ),
        _parent("review_item", "answer_sheet_id", "answer_sheet"),
        _parent("review_item", "ai_grade_id", "ai_grade"),
        _parent("review_item", "human_grade_id", "human_grade"),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_review_item")),
        sqlite_autoincrement=True,
    )
    _index("review_item", "answer_sheet_id")
    _index("review_item", "ai_grade_id")
    op.execute(sqltext=NO_UPDATE.format(table="human_grade", what="human grades"))
    op.execute(sqltext=NO_UPDATE.format(table="review_item", what="review decisions"))


def downgrade() -> None:
    op.execute(sqltext="DROP TRIGGER review_item_no_update")
    op.execute(sqltext="DROP TRIGGER human_grade_no_update")
    op.drop_table(table_name="review_item")  # its indexes go with it
    op.drop_table(table_name="human_grade")
