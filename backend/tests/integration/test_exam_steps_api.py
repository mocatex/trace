"""Starting the scans and going back to setup (M3.2, spec §5)."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from tests.helpers import create_class, create_course, create_exam, create_exercise, create_module
from trace_app.db.base import utc_now
from trace_app.db.engine import create_session_factory
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.course import Module
from trace_app.db.models.exam import Exam


@pytest.fixture
def session(client: TestClient, engine: Engine) -> Iterator[Session]:
    with create_session_factory(engine=engine)() as session:
        yield session


@pytest.fixture
def exam_id(client: TestClient) -> int:
    course_id: int = create_course(
        client, class_id=create_class(client), module_id=create_module(client), term="2026/27"
    )
    return create_exam(client, course_id)


def form_ids(client: TestClient, exam_id: int) -> list[int]:
    return [form["id"] for form in client.get(url=f"/api/exams/{exam_id}").json()["forms"]]


def start(client: TestClient, exam_id: int) -> Response:
    return client.post(url=f"/api/exams/{exam_id}/start-scans")


def test_the_scans_start_once_every_form_has_an_exercise(client: TestClient, exam_id: int) -> None:
    [form_a] = form_ids(client, exam_id)
    empty: Response = start(client, exam_id)
    assert (empty.status_code, empty.json()["code"], empty.json()["ids"]) == (
        409,
        "exam_form_empty",
        [form_a],
    )
    create_exercise(client, form_a)  # its rubric is still a draft: that's fine for the scans
    client.post(url=f"/api/exams/{exam_id}/variants", json={})
    create_exercise(client, form_a)  # B was copied before: A has 2 exercises, B 1

    started: Response = start(client, exam_id)
    assert started.status_code == 200
    assert (started.json()["status"], started.json()["empty_forms"]) == ("ingest", 0)


def test_variants_need_an_exercise_each(client: TestClient, exam_id: int) -> None:
    [form_a] = form_ids(client, exam_id)
    create_exercise(client, form_a)
    client.post(url=f"/api/exams/{exam_id}/variants", json={})
    [_, form_b] = form_ids(client, exam_id)
    exercise_b: Any = client.get(url=f"/api/exams/{exam_id}").json()["forms"][1]["exercises"][0]
    client.post(url="/api/exercises/delete", json={"ids": [exercise_b["id"]]})

    refused: Response = start(client, exam_id)
    assert (refused.status_code, refused.json()["ids"]) == (409, [form_b])


def test_back_to_setup_unlocks_the_structure(
    client: TestClient, session: Session, exam_id: int
) -> None:
    [form_a] = form_ids(client, exam_id)
    create_exercise(client, form_a)
    assert start(client, exam_id).status_code == 200
    again: Response = start(client, exam_id)
    assert (again.status_code, again.json()["code"]) == (409, "exam_status_change")

    back: Response = client.post(url=f"/api/exams/{exam_id}/back-to-setup")
    assert (back.status_code, back.json()["status"]) == (200, "setup")
    assert client.post(url=f"/api/exams/{exam_id}/variants", json={}).status_code == 201
    twice: Response = client.post(url=f"/api/exams/{exam_id}/back-to-setup")
    assert (twice.status_code, twice.json()["code"]) == (409, "exam_status_change")

    events: list[AuditEvent] = list(
        session.scalars(
            statement=select(AuditEvent)
            .where(AuditEvent.action == "status_changed")
            .order_by(AuditEvent.id)
        )
    )
    assert [e.payload for e in events] == [
        {"from": "setup", "to": "ingest"},
        {"from": "ingest", "to": "setup"},
    ]


def test_no_way_back_once_grading_started(
    client: TestClient, session: Session, exam_id: int
) -> None:
    session.execute(statement=update(table=Exam).values(status="grading"))
    session.commit()
    back: Response = client.post(url=f"/api/exams/{exam_id}/back-to-setup")
    assert (back.status_code, back.json()["code"]) == (409, "exam_status_change")


def test_archived_exams_keep_their_status(
    client: TestClient, session: Session, exam_id: int
) -> None:
    [form_a] = form_ids(client, exam_id)
    create_exercise(client, form_a)
    session.execute(statement=update(table=Module).values(archived_at=utc_now()))
    session.commit()
    refused: Response = start(client, exam_id)
    assert (refused.status_code, refused.json()["code"]) == (409, "module_archived")
