"""Late exams (M11 step 7): a variant added after the scans started (`exam_form.added_late`), the
version a student without a copy writes later (`absence.late_form_id`), and a new reason in the
review set, `few_answers`.

Revision 0035, after 0034, created 2026-12-29 20:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NO_UPDATE = """
    CREATE TRIGGER review_item_no_update BEFORE UPDATE ON review_item
    BEGIN
        SELECT RAISE(ABORT, 'review decisions are never changed');
    END
"""


def _review_reasons(reasons: str) -> None:
    """The table is made again with the new check; its trigger goes with the old one."""
    name: str = op.f(name="ck_review_item_reason")
    with op.batch_alter_table(
        "review_item", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_constraint(name, type_="check")
        batch_op.create_check_constraint(name, sa.text(f"reason IN ({reasons})"))
    op.execute(sqltext=NO_UPDATE)


def upgrade() -> None:
    # A plain ADD COLUMN: SQLite keeps the table and its AUTOINCREMENT.
    op.add_column(
        "exam_form",
        sa.Column("added_late", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    with op.batch_alter_table(
        "absence", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.add_column(sa.Column("late_form_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            constraint_name=op.f(name="fk_absence_late_form_id_exam_form"),
            referent_table="exam_form",
            local_cols=["late_form_id"],
            remote_cols=["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(op.f(name="ix_absence_late_form_id"), ["late_form_id"])
    _review_reasons("'flag', 'consistency', 'few_answers', 'sample'")


def downgrade() -> None:
    op.execute(sqltext="DROP TRIGGER review_item_no_update")
    op.execute(sqltext="UPDATE review_item SET reason = 'sample' WHERE reason = 'few_answers'")
    _review_reasons("'flag', 'consistency', 'sample'")
    with op.batch_alter_table(
        "absence", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_index(op.f(name="ix_absence_late_form_id"))
        batch_op.drop_constraint(op.f(name="fk_absence_late_form_id_exam_form"), type_="foreignkey")
        batch_op.drop_column("late_form_id")
    with op.batch_alter_table(
        "exam_form", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_column("added_late")
