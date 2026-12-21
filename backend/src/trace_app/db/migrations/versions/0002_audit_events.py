"""Audit events: one row per change, protected against changes by a trigger.

Revision 0002, after 0001, created 2026-12-21 17:15.

Careful: a later batch migration of audit_event rebuilds the table and drops the trigger;
such a migration must create it again (test_audit_events_cannot_be_changed would fail).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("entity_type", sa.String(), nullable=False),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_audit_event")),
    )
    with op.batch_alter_table(table_name="audit_event", schema=None) as batch_op:
        batch_op.create_index(
            index_name=batch_op.f(name="ix_audit_event_entity_type_entity_id"),
            columns=["entity_type", "entity_id"],
            unique=False,
        )
    op.execute(
        sqltext="""
        CREATE TRIGGER audit_event_no_update BEFORE UPDATE ON audit_event
        BEGIN
            SELECT RAISE(ABORT, 'audit events are never changed');
        END
        """
    )


def downgrade() -> None:
    op.execute(sqltext="DROP TRIGGER audit_event_no_update")
    with op.batch_alter_table(table_name="audit_event", schema=None) as batch_op:
        batch_op.drop_index(index_name=batch_op.f(name="ix_audit_event_entity_type_entity_id"))
    op.drop_table(table_name="audit_event")
