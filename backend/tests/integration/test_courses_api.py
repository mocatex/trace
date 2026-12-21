"""Modules and courses through the API, on a real (temporary) database."""

from collections.abc import Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from tests.helpers import create_class, create_course, create_module
from trace_app.db.models.audit import AuditEvent

# --- Modules -----------------------------------------------------------------------------


def test_create_and_list_modules(client: TestClient) -> None:
    create_module(client, code="m320", name="  Objektorientiert   programmieren ")
    create_module(client, code="m319", name="")  # an empty name counts as none

    listed: Any = client.get(url="/api/modules").json()

    assert [(m["code"], m["name"], m["course_count"]) for m in listed] == [
        ("m319", None, 0),
        ("m320", "Objektorientiert programmieren", 0),
    ]


def test_module_codes_are_unique_ignoring_case(client: TestClient) -> None:
    create_module(client, code="m319")

    response: Response = client.post(url="/api/modules", json={"code": "M319"})

    assert response.status_code == 409
    assert response.json()["code"] == "module_code_taken"


@pytest.mark.parametrize(argnames="code", argvalues=["m 319", "m319!", "mödul", "", "m" * 21])
def test_module_codes_are_short_without_spaces(client: TestClient, code: str) -> None:
    response: Response = client.post(url="/api/modules", json={"code": code})

    assert response.status_code == 422


def test_edit_module(client: TestClient) -> None:
    module_id: int = create_module(client, code="m319")
    other_id: int = create_module(client, code="m320")

    edited: Response = client.put(
        url=f"/api/modules/{module_id}", json={"code": "M319", "name": "Applikationen"}
    )
    taken: Response = client.put(url=f"/api/modules/{other_id}", json={"code": "m319"})

    assert edited.json() == {"id": module_id, "code": "M319", "name": "Applikationen"}
    assert taken.status_code == 409


def test_modules_can_be_deleted_only_while_unused(client: TestClient) -> None:
    unused_a: int = create_module(client, code="m114")
    unused_b: int = create_module(client, code="m122")
    used: int = create_module(client, code="m319")
    create_course(client, class_id=create_class(client), module_id=used, term="2026/27")

    in_use: Response = client.post(url="/api/modules/delete", json={"ids": [unused_a, used]})
    deleted: Response = client.post(url="/api/modules/delete", json={"ids": [unused_a, unused_b]})

    assert (in_use.status_code, in_use.json()["code"]) == (409, "module_in_use")
    assert in_use.json()["ids"] == [used]
    assert deleted.status_code == 204
    listed: Any = client.get(url="/api/modules").json()
    assert [(m["code"], m["course_count"]) for m in listed] == [("m319", 1)]


# --- Courses -----------------------------------------------------------------------------


def test_courses_are_listed_newest_term_first(client: TestClient) -> None:
    class_id: int = create_class(client)
    m319: int = create_module(client, code="m319", name="Applikationen")
    m320: int = create_module(client, code="m320")
    for module_id, term in [
        (m319, "2025/26"),
        (m320, "Sommerkurs"),  # a term TRACE doesn't recognize: last
        (m320, "HS26"),
        (m319, "HS26"),
        (m320, "FS27"),
    ]:
        create_course(client, class_id=class_id, module_id=module_id, term=term)

    listed: Any = client.get(url=f"/api/classes/{class_id}/courses").json()

    assert [(c["module"]["code"], c["term"]) for c in listed] == [
        ("m320", "FS27"),
        ("m319", "HS26"),
        ("m320", "HS26"),
        ("m319", "2025/26"),
        ("m320", "Sommerkurs"),
    ]
    assert listed[1]["module"] == {"id": m319, "code": "m319", "name": "Applikationen"}


def test_a_class_takes_a_module_once_per_term(client: TestClient) -> None:
    class_id: int = create_class(client, name="INF23a")
    other_class: int = create_class(client, name="INF23b")
    module_id: int = create_module(client)
    create_course(client, class_id=class_id, module_id=module_id, term="HS26")

    duplicate: Response = client.post(
        url=f"/api/classes/{class_id}/courses", json={"module_id": module_id, "term": "hs26"}
    )

    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "course_exists"
    create_course(client, class_id=class_id, module_id=module_id, term="FS27")  # other term
    create_course(client, class_id=other_class, module_id=module_id, term="HS26")  # other class


def test_course_needs_an_existing_class_and_module(client: TestClient) -> None:
    class_id: int = create_class(client)

    no_module: Response = client.post(
        url=f"/api/classes/{class_id}/courses", json={"module_id": 999, "term": "HS26"}
    )
    no_class: Response = client.get(url="/api/classes/999/courses")

    assert no_module.json()["code"] == "module_not_found"
    assert no_class.json()["code"] == "class_not_found"


def test_edit_course(client: TestClient) -> None:
    class_a: int = create_class(client, name="INF23a")
    class_b: int = create_class(client, name="INF23b")
    m319: int = create_module(client, code="m319")
    m320: int = create_module(client, code="m320")
    course_id: int = create_course(client, class_id=class_a, module_id=m319, term="HS26")
    create_course(client, class_id=class_b, module_id=m320, term="FS27")

    edited: Response = client.put(
        url=f"/api/courses/{course_id}",
        json={"class_id": class_b, "module_id": m320, "term": "2026/27"},
    )
    taken: Response = client.put(
        url=f"/api/courses/{course_id}",
        json={"class_id": class_b, "module_id": m320, "term": "fs27"},
    )

    assert edited.status_code == 200
    assert (edited.json()["class_id"], edited.json()["module"]["code"]) == (class_b, "m320")
    assert taken.json()["code"] == "course_exists"


def test_delete_courses(client: TestClient) -> None:
    class_id: int = create_class(client)
    module_id: int = create_module(client)
    hs26: int = create_course(client, class_id, module_id, term="HS26")
    fs27: int = create_course(client, class_id, module_id, term="FS27")

    deleted: Response = client.post(url="/api/courses/delete", json={"ids": [hs26, fs27]})

    assert deleted.status_code == 204
    assert client.get(url=f"/api/classes/{class_id}/courses").json() == []
    again: Response = client.post(url="/api/courses/delete", json={"ids": [hs26]})
    assert again.status_code == 404


def test_courses_of_an_archived_class_are_read_only(client: TestClient) -> None:
    class_id: int = create_class(client)
    module_id: int = create_module(client)
    course_id: int = create_course(client, class_id, module_id, term="HS26")
    client.post(url="/api/classes/archive", json={"ids": [class_id]})

    new: Response = client.post(
        url=f"/api/classes/{class_id}/courses", json={"module_id": module_id, "term": "FS27"}
    )
    deleted: Response = client.post(url="/api/courses/delete", json={"ids": [course_id]})

    assert new.json()["code"] == "class_archived"
    assert deleted.json()["code"] == "class_archived"
    assert len(client.get(url=f"/api/classes/{class_id}/courses").json()) == 1


def test_term_suggestions(client: TestClient) -> None:
    suggestions: Any = client.get(url="/api/courses/term-suggestions").json()

    assert len(suggestions) == 4
    assert "/" in suggestions[0]
    assert suggestions[1][:2] in ("HS", "FS")


def test_course_changes_are_audited_with_their_class(client: TestClient, engine: Engine) -> None:
    class_id: int = create_class(client)
    module_id: int = create_module(client)
    course_id: int = create_course(client, class_id, module_id, term="HS26")
    client.put(
        url=f"/api/courses/{course_id}",
        json={"class_id": class_id, "module_id": module_id, "term": "FS27"},
    )

    with Session(bind=engine) as session:
        events: Sequence[AuditEvent] = session.scalars(
            statement=select(AuditEvent)
            .where(AuditEvent.entity_type == "course")
            .order_by(AuditEvent.id)
        ).all()

    assert [(e.action, e.class_id) for e in events] == [
        ("created", class_id),
        ("edited", class_id),
    ]
    assert events[1].payload == {"term": {"from": "HS26", "to": "FS27"}}


def test_deleting_a_class_deletes_its_courses(client: TestClient, engine: Engine) -> None:
    class_id: int = create_class(client)
    create_course(client, class_id, module_id=create_module(client), term="HS26")

    with engine.begin() as connection:  # the trash (M14) will do this
        connection.execute(statement=text(text=f"DELETE FROM school_class WHERE id = {class_id}"))

    listed: Any = client.get(url="/api/modules").json()
    assert listed[0]["course_count"] == 0
