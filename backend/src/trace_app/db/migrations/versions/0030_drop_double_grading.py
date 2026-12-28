"""Double grading is dropped (moved to the backlog, 29.12.2026): the two exam settings go
from every exam and from the defaults for new exams, and `ai_grade.run_index` (always 1)
goes with them. `ai_grade` is rebuilt keeping AUTOINCREMENT (a deleted grade's id is never
reused), and its trigger is created again (AI grades are never changed).

Revision 0030, after 0029, created 2026-12-29 10:00.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DROPPED: tuple[str, ...] = ("double_grading", "double_grading_threshold")

NO_UPDATE = """
    CREATE TRIGGER ai_grade_no_update BEFORE UPDATE ON ai_grade
    BEGIN
        SELECT RAISE(ABORT, 'AI grades are never changed');
    END
"""


def _without(raw: object) -> str | None:
    """The settings JSON without the dropped keys; None when nothing changes."""
    settings: object = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(settings, dict) or not any(key in settings for key in DROPPED):
        return None
    return json.dumps({k: v for k, v in settings.items() if k not in DROPPED})


def upgrade() -> None:
    connection: sa.Connection = op.get_bind()
    for exam_id, raw in connection.execute(sa.text("SELECT id, settings FROM exam")).all():
        new: str | None = _without(raw)
        if new is not None:
            connection.execute(
                sa.text("UPDATE exam SET settings = :s WHERE id = :id"), {"s": new, "id": exam_id}
            )
    for setting_id, raw in connection.execute(
        sa.text("SELECT id, value FROM setting WHERE key = 'exam_defaults'")
    ).all():
        new = _without(raw)
        if new is not None:
            connection.execute(
                sa.text("UPDATE setting SET value = :v WHERE id = :id"),
                {"v": new, "id": setting_id},
            )
    op.execute(sqltext="DROP TRIGGER ai_grade_no_update")
    with op.batch_alter_table(
        table_name="ai_grade", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_constraint(
            constraint_name=batch_op.f(name="ck_ai_grade_run_index"), type_="check"
        )
        batch_op.drop_column(column_name="run_index")
    op.execute(sqltext=NO_UPDATE)


def downgrade() -> None:
    op.execute(sqltext="DROP TRIGGER ai_grade_no_update")
    with op.batch_alter_table(
        table_name="ai_grade", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.add_column(
            sa.Column("run_index", sa.Integer(), nullable=False, server_default="1")
        )
        batch_op.create_check_constraint(
            constraint_name=batch_op.f(name="ck_ai_grade_run_index"), condition="run_index >= 1"
        )
    op.execute(sqltext=NO_UPDATE)
