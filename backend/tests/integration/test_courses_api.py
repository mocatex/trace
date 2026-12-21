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

    assert edited.json() == {
        "id": module_id,
        "code": "M319",
        "name": "Applikationen",
        "archived_at": None,
    }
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


def test_archived_modules_are_listed_apart_and_read_only(client: TestClient) -> None:
    old: int = create_module(client, code="m100", name="Old")
    create_module(client, code="m319")
    class_id: int = create_class(client)
    course: int = create_course(client, class_id, module_id=old, term="2025/26")

    archived: Response = client.post(url="/api/modules/archive", json={"ids": [old, old]})
    edit: Response = client.put(url=f"/api/modules/{old}", json={"code": "m101"})
    new_course: Response = client.post(
        url=f"/api/classes/{class_id}/courses", json={"module_id": old, "term": "2026/27"}
    )
    term_fix: Response = client.put(
        url=f"/api/courses/{course}",
        json={"class_id": class_id, "module_id": old, "term": "HS25"},
    )

    assert archived.status_code == 204
    active: Any = client.get(url="/api/modules").json()
    archived_list: Any = client.get(url="/api/modules", params={"archived": True}).json()
    assert [m["code"] for m in active] == ["m319"]
    assert [(m["code"], m["course_count"]) for m in archived_list] == [("m100", 1)]
    assert archived_list[0]["archived_at"] is not None
    assert (edit.status_code, edit.json()["code"]) == (409, "module_archived")
    assert (new_course.status_code, new_course.json()["code"]) == (409, "module_archived")
    assert term_fix.status_code == 200  # its existing course stays as it is (and editable)

    unarchived: Response = client.post(url="/api/modules/unarchive", json={"ids": [old]})

    assert unarchived.status_code == 204
    assert client.put(url=f"/api/modules/{old}", json={"code": "m101"}).status_code == 200


def test_get_module(client: TestClient) -> None:
    module_id: int = create_module(client, code="m319", name="Applikationen")

    found: Response = client.get(url=f"/api/modules/{module_id}")
    missing: Response = client.get(url="/api/modules/999")

    assert found.json() == {
        "id": module_id,
        "code": "m319",
        "name": "Applikationen",
        "archived_at": None,
    }
    assert (missing.status_code, missing.json()["code"]) == (404, "module_not_found")


# --- Courses -----------------------------------------------------------------------------


def test_courses_are_listed_newest_term_first(client: TestClient) -> None:
    """Newest term first; within a term by class, then module (see also the next test)."""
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
    assert listed[1]["module"] == {
        "id": m319,
        "code": "m319",
        "name": "Applikationen",
        "archived_at": None,
    }
    assert listed[1]["school_class"]["name"] == "INF23a"


def test_terms_starting_together_stay_in_blocks(client: TestClient) -> None:
    """ "2026/27" and "HS26" both start on 1 August 2026; their courses don't interleave."""
    inf23a: int = create_class(client, name="INF23a")
    inf23b: int = create_class(client, name="INF23b")
    m319: int = create_module(client, code="m319")
    for class_id, term in [
        (inf23b, "HS26"),
        (inf23a, "2026/27"),
        (inf23a, "HS26"),
        (inf23b, "2026/27"),
    ]:
        create_course(client, class_id=class_id, module_id=m319, term=term)

    listed: Any = client.get(url="/api/courses").json()

    assert [(c["term"], c["school_class"]["name"]) for c in listed] == [
        ("2026/27", "INF23a"),
        ("2026/27", "INF23b"),
        ("HS26", "INF23a"),
        ("HS26", "INF23b"),
    ]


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
    assert (edited.json()["school_class"]["id"], edited.json()["module"]["code"]) == (
        class_b,
        "m320",
    )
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


def test_all_courses_and_the_courses_of_a_module(client: TestClient) -> None:
    m319: int = create_module(client, code="m319")
    m320: int = create_module(client, code="m320")
    inf23a: int = create_class(client, name="INF23a")
    inf23b: int = create_class(client, name="INF23b")
    inf21a: int = create_class(client, name="INF21a")
    create_course(client, class_id=inf23b, module_id=m319, term="HS26")
    create_course(client, class_id=inf23a, module_id=m320, term="HS26")
    create_course(client, class_id=inf23a, module_id=m319, term="HS26")
    create_course(client, class_id=inf21a, module_id=m319, term="2023/24")
    client.post(url="/api/classes/archive", json={"ids": [inf21a]})

    active: Any = client.get(url="/api/courses").json()
    archived: Any = client.get(url="/api/courses", params={"archived": True}).json()
    of_m319: Any = client.get(url=f"/api/modules/{m319}/courses").json()

    def names(rows: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
        return [(c["term"], c["school_class"]["name"], c["module"]["code"]) for c in rows]

    assert names(rows=active) == [
        ("HS26", "INF23a", "m319"),
        ("HS26", "INF23a", "m320"),
        ("HS26", "INF23b", "m319"),
    ]
    assert names(rows=archived) == [("2023/24", "INF21a", "m319")]
    assert names(rows=of_m319) == [  # archived classes included: everyone who took it
        ("HS26", "INF23a", "m319"),
        ("HS26", "INF23b", "m319"),
        ("2023/24", "INF21a", "m319"),
    ]
    assert of_m319[2]["school_class"]["archived_at"] is not None
    assert client.get(url="/api/modules/999/courses").status_code == 404
    one: Any = client.get(url=f"/api/courses/{of_m319[0]['id']}").json()
    assert (one["term"], one["school_class"]["name"], one["module"]["code"]) == (
        "HS26",
        "INF23a",
        "m319",
    )
    assert client.get(url="/api/courses/999").json()["code"] == "course_not_found"
