"""The teacher's note on an answer (M10 step 3, spec §4.5 "Re-run with context"): added to
every grading call of that answer until removed; each grade keeps the note it was made with
(ai_grade.teacher_context, there since 0023).

Revision 0032, after 0031, created 2026-12-29 18:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A plain ADD COLUMN: SQLite keeps the table, its triggers and its AUTOINCREMENT.
    op.add_column("answer_sheet", sa.Column("teacher_note", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table(
        "answer_sheet", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_column("teacher_note")
