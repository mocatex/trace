"""The trash (M14 step 1, spec §4.12): `trash_entry`, and `trash_id` on what can be in it.

Revision 0043, after 0042, created 2026-12-29.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0043"
down_revision: str | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES: tuple[str, ...] = ("school_class", "course", "exam")


def upgrade() -> None:
    op.create_table(
        "trash_entry",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("folder", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("kind IN ('class', 'exam')", name=op.f("ck_trash_entry_kind")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trash_entry")),
        sa.UniqueConstraint("folder", name=op.f("uq_trash_entry_folder")),
        sqlite_autoincrement=True,
    )
    for table in TABLES:  # rebuilt: SQLite can't add a foreign key to an existing table
        with op.batch_alter_table(
            table, recreate="always", table_kwargs={"sqlite_autoincrement": True}
        ) as batch_op:
            batch_op.add_column(sa.Column("trash_id", sa.Integer(), nullable=True))
            batch_op.create_foreign_key(
                constraint_name=op.f(f"fk_{table}_trash_id_trash_entry"),
                referent_table="trash_entry",
                local_cols=["trash_id"],
                remote_cols=["id"],
                ondelete="RESTRICT",
            )
            batch_op.create_index(op.f(f"ix_{table}_trash_id"), ["trash_id"])


def downgrade() -> None:
    for table in TABLES:
        with op.batch_alter_table(
            table, recreate="always", table_kwargs={"sqlite_autoincrement": True}
        ) as batch_op:
            batch_op.drop_index(op.f(f"ix_{table}_trash_id"))
            batch_op.drop_constraint(op.f(f"fk_{table}_trash_id_trash_entry"), type_="foreignkey")
            batch_op.drop_column("trash_id")
    op.drop_table("trash_entry")
