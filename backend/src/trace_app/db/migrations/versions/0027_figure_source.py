"""Where an imported figure was cut from (M8 step 5c, spec §4.1).

`figure.source_page` and `figure.source_box`: the page of its exercise's import and the area
cut from it, so the teacher can cut it again from the page. Both empty for every other figure
(and for figures imported before this revision).

Revision 0027, after 0026, created 2026-12-28 16:00.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Rebuilt (a check constraint can't be added otherwise), keeping its AUTOINCREMENT (0014).
    with op.batch_alter_table(
        table_name="figure", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.add_column(column=sa.Column("source_page", sa.Integer(), nullable=True))
        batch_op.add_column(column=sa.Column("source_box", sa.JSON(), nullable=True))
        batch_op.create_check_constraint(
            constraint_name=op.f(name="ck_figure_source"),
            condition=(
                "(source_page IS NULL) = (source_box IS NULL) AND "
                "(source_page IS NULL OR source_page >= 1)"
            ),
        )


def downgrade() -> None:
    with op.batch_alter_table(
        table_name="figure", recreate="always", table_kwargs={"sqlite_autoincrement": True}
    ) as batch_op:
        batch_op.drop_constraint(constraint_name=op.f(name="ck_figure_source"), type_="check")
        batch_op.drop_column(column_name="source_box")
        batch_op.drop_column(column_name="source_page")
