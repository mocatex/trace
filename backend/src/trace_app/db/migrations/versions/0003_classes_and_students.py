"""Classes and students; audit events get the class they belong to.

Revision 0003, after 0002, created 2026-12-21 17:52.

Adding the foreign key rebuilds audit_event (SQLite batch mode), which drops its trigger:
it is created again below.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AUDIT_TRIGGER = """
    CREATE TRIGGER audit_event_no_update BEFORE UPDATE ON audit_event
    BEGIN
        SELECT RAISE(ABORT, 'audit events are never changed');
    END
"""


def upgrade() -> None:
    op.create_table(
        "school_class",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_school_class")),
        sa.UniqueConstraint("name", name=op.f(name="uq_school_class_name")),
    )
    op.create_table(
        "student",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("class_id", sa.Integer(), nullable=False),
        sa.Column("last_name", sa.String(), nullable=False),
        sa.Column("first_name", sa.String(), nullable=False),
        sa.Column("student_number", sa.String(), nullable=True),
        sa.Column("left_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            columns=["class_id"],
            refcolumns=["school_class.id"],
            name=op.f(name="fk_student_class_id_school_class"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_student")),
    )
    with op.batch_alter_table(table_name="student", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_student_class_id"), columns=["class_id"], unique=False
        )

    with op.batch_alter_table(table_name="audit_event", schema=None) as batch_op:
        batch_op.add_column(sa.Column("class_id", sa.Integer(), nullable=True))
        batch_op.create_index(
            index_name=batch_op.f(name="ix_audit_event_class_id"),
            columns=["class_id"],
            unique=False,
        )
        batch_op.create_foreign_key(
            constraint_name=batch_op.f(name="fk_audit_event_class_id_school_class"),
            referent_table="school_class",
            local_cols=["class_id"],
            remote_cols=["id"],
            ondelete="CASCADE",
        )
    op.execute(sqltext=AUDIT_TRIGGER)


def downgrade() -> None:
    with op.batch_alter_table(table_name="audit_event", schema=None) as batch_op:
        batch_op.drop_constraint(
            constraint_name=batch_op.f(name="fk_audit_event_class_id_school_class"),
            type_="foreignkey",
        )
        batch_op.drop_index(index_name=batch_op.f(name="ix_audit_event_class_id"))
        batch_op.drop_column(column_name="class_id")
    op.execute(sqltext=AUDIT_TRIGGER)

    with op.batch_alter_table(table_name="student", schema=None) as batch_op:
        batch_op.drop_index(index_name=batch_op.f(name="ix_student_class_id"))
    op.drop_table(table_name="student")
    op.drop_table(table_name="school_class")
