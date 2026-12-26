"""region: a third kind, `name`: the name box (M6)

The name box is drawn once per form; the AI never sees it (like a mask), and the Students
step shows it cut from each copy to match it with a student. Only the CHECK constraint on
`kind` changes; existing regions stay as they are (the name field was drawn as a mask).

Revision 0020, after 0019, created 2026-12-26 12:00.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _kinds(condition: str) -> None:
    # A changed CHECK constraint needs the table rebuilt; AUTOINCREMENT (0015) passed again.
    with op.batch_alter_table(
        table_name="region", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_constraint(constraint_name=op.f(name="ck_region_kind"), type_="check")
        batch_op.create_check_constraint(
            constraint_name=op.f(name="ck_region_kind"), condition=condition
        )


def upgrade() -> None:
    _kinds("kind IN ('answer', 'mask', 'name')")


def downgrade() -> None:
    op.execute(sqltext="UPDATE region SET kind = 'mask' WHERE kind = 'name'")  # still hidden
    _kinds("kind IN ('answer', 'mask')")
