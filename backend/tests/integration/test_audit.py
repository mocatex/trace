from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from trace_app.db.engine import create_db_engine, create_session_factory
from trace_app.db.migrate import upgrade_database
from trace_app.db.models.audit import AuditEvent
from trace_app.services import audit
from trace_app.storage.data_dir import DataDir


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    """A migrated database (with the migration's trigger) in a temporary folder."""
    data_dir = DataDir(root=tmp_path)
    engine = create_db_engine(path=data_dir.database)
    upgrade_database(engine=engine, data_dir=data_dir)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with create_session_factory(engine=engine)() as session:
        yield session


def test_record_describes_the_changed_row(session: Session) -> None:
    changed = AuditEvent(entity_type="demo", entity_id=7, action="created")  # any row will do
    session.add(instance=changed)

    event: AuditEvent = audit.record(
        session, entity=changed, action="renamed", payload={"to": "M3A"}
    )
    session.commit()

    stored: AuditEvent = session.scalars(
        statement=select(AuditEvent).where(AuditEvent.id == event.id)
    ).one()
    assert (stored.entity_type, stored.entity_id) == ("audit_event", changed.id)
    assert stored.action == "renamed"
    assert stored.payload == {"to": "M3A"}
    assert stored.created_at.tzinfo is not None


def test_nothing_is_stored_without_commit(engine: Engine, session: Session) -> None:
    changed = AuditEvent(entity_type="demo", entity_id=7, action="created")
    session.add(instance=changed)
    audit.record(session, entity=changed, action="renamed")
    session.rollback()  # e.g. the change itself failed

    with create_session_factory(engine=engine)() as other:
        assert other.scalars(statement=select(AuditEvent)).all() == []


def test_audit_events_cannot_be_changed(session: Session) -> None:
    session.add(instance=AuditEvent(entity_type="student", entity_id=1, action="created"))
    session.commit()

    with pytest.raises(expected_exception=IntegrityError, match="audit events are never changed"):
        session.execute(statement=update(table=AuditEvent).values(action="deleted"))
