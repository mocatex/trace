"""answer_sheet: how much is written in each answer, and the teacher's blank choice

`ink` (mm² written inside the answer's regions) with `ink_version` (what it was measured on),
measured when needed (services/blanks.py); `blank_choice` keeps the teacher's decision.
Existing answers aren't measured yet: both stay empty.

Revision 0019, after 0018, created 2026-12-25 12:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A new CHECK constraint needs the table rebuilt; AUTOINCREMENT (0014) passed again.
    with op.batch_alter_table(
        table_name="answer_sheet", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.add_column(column=sa.Column("ink", sa.Float(), nullable=True))
        batch_op.add_column(column=sa.Column("ink_version", sa.String(), nullable=True))
        batch_op.add_column(column=sa.Column("blank_choice", sa.Boolean(), nullable=True))
        batch_op.create_check_constraint(
            constraint_name=op.f(name="ck_answer_sheet_ink_measured"),
            condition="(ink IS NULL) = (ink_version IS NULL)",
        )


def downgrade() -> None:
    with op.batch_alter_table(
        table_name="answer_sheet", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_constraint(
            constraint_name=op.f(name="ck_answer_sheet_ink_measured"), type_="check"
        )
        for column in ("blank_choice", "ink_version", "ink"):
            batch_op.drop_column(column_name=column)
