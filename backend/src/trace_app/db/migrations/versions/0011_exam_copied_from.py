"""exam copied from

Revision 0011, after 0010, created 2026-12-23 12:00.

The exam a copy was made from ("Copy exam to another course"); forgotten (NULL) when that
exam is deleted.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table(table_name="exam", schema=None) as batch_op:
        batch_op.add_column(sa.Column("copied_from_exam_id", sa.Integer(), nullable=True))
        batch_op.create_index(
            index_name=batch_op.f(name="ix_exam_copied_from_exam_id"),
            columns=["copied_from_exam_id"],
            unique=False,
        )
        batch_op.create_foreign_key(
            constraint_name=batch_op.f(name="fk_exam_copied_from_exam_id_exam"),
            referent_table="exam",
            local_cols=["copied_from_exam_id"],
            remote_cols=["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table(table_name="exam", schema=None) as batch_op:
        batch_op.drop_constraint(
            constraint_name=batch_op.f(name="fk_exam_copied_from_exam_id_exam"),
            type_="foreignkey",
        )
        batch_op.drop_index(index_name=batch_op.f(name="ix_exam_copied_from_exam_id"))
        batch_op.drop_column(column_name="copied_from_exam_id")
