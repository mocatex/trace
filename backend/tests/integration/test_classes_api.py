"""Classes and students through the API, on a real (temporary) database."""

from collections.abc import Sequence
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from tests.helpers import add_student, create_class
from trace_app.db.models.audit import AuditEvent


def test_create_and_list_classes(client: TestClient) -> None:
    create_class(client, name="  INF23b ")
    create_class(client, name="INF23a")

    listed: Any = client.get(url="/api/classes").json()

    assert [(c["name"], c["student_count"]) for c in listed] == [("INF23a", 0), ("INF23b", 0)]


def test_class_names_are_unique_ignoring_case(client: TestClient) -> None:
    create_class(client, name="INF23a")

    response: Response = client.post(url="/api/classes", json={"name": "inf23A"})

    assert response.status_code == 409
    assert response.json()["code"] == "class_name_taken"


def test_rename_class(client: TestClient) -> None:
    class_id: int = create_class(client, name="INF23a")
    create_class(client, name="INF23b")
    add_student(client, class_id, last="Zürcher", first="Tim")
    add_student(client, class_id, last="Ärni", first="Lea")

    renamed: Any = client.put(url=f"/api/classes/{class_id}", json={"name": "INF23c"}).json()
    unchanged: Any = client.put(url=f"/api/classes/{class_id}", json={"name": "INF23c"}).json()

    assert renamed["name"] == "INF23c"
    # Both answers carry the students, sorted, like GET /api/classes/{id}.
    assert [s["last_name"] for s in renamed["students"]] == ["Ärni", "Zürcher"]
    assert [s["last_name"] for s in unchanged["students"]] == ["Ärni", "Zürcher"]
    assert client.put(url=f"/api/classes/{class_id}", json={"name": "INF23b"}).status_code == 409


def test_unknown_class_is_404_with_a_code(client: TestClient) -> None:
    response: Response = client.get(url="/api/classes/999")

    assert response.status_code == 404
    assert response.json()["code"] == "class_not_found"


def test_students_are_sorted_and_duplicates_refused(client: TestClient) -> None:
    class_id: int = create_class(client)
    add_student(client, class_id, last="Zürcher", first="Tim")
    add_student(client, class_id, last="Ärni", first="Lea")

    duplicate: Response = client.post(
        url=f"/api/classes/{class_id}/students", json={"last_name": "arni", "first_name": "LEA"}
    )
    students: Any = client.get(url=f"/api/classes/{class_id}").json()["students"]

    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "student_exists"
    assert [s["last_name"] for s in students] == ["Ärni", "Zürcher"]


def test_edit_student(client: TestClient) -> None:
    class_id: int = create_class(client)
    student_id: int = add_student(client, class_id, last="Muller", first="Anna")

    response: Response = client.put(
        url=f"/api/students/{student_id}",
        json={"last_name": " Müller ", "first_name": "Anna"},
    )

    assert response.json()["last_name"] == "Müller"


def test_leaving_and_rejoining_several_students(client: TestClient) -> None:
    class_id: int = create_class(client)
    anna: int = add_student(client, class_id, last="Müller", first="Anna")
    ben: int = add_student(client, class_id, last="Keller", first="Ben")

    left: Response = client.post(url="/api/students/leave", json={"ids": [anna, ben]})
    count_while_left: Any = client.get(url="/api/classes").json()[0]["student_count"]
    client.post(url="/api/students/rejoin", json={"ids": [ben]})

    assert left.status_code == 204
    assert count_while_left == 0
    listed: Any = client.get(url=f"/api/classes/{class_id}").json()["students"]
    assert [(s["first_name"], s["left_at"] is not None) for s in listed] == [
        ("Ben", False),
        ("Anna", True),
    ]


def test_batch_actions_need_existing_ids(client: TestClient) -> None:
    class_id: int = create_class(client)
    anna: int = add_student(client, class_id, last="Müller", first="Anna")

    unknown: Response = client.post(url="/api/students/leave", json={"ids": [anna, 999]})
    empty: Response = client.post(url="/api/students/leave", json={"ids": []})

    assert (unknown.status_code, unknown.json()["ids"]) == (404, [999])
    assert empty.status_code == 422
    assert client.get(url=f"/api/classes/{class_id}").json()["students"][0]["left_at"] is None


def test_remove_students_without_exam_data(client: TestClient) -> None:
    class_id: int = create_class(client)
    anna: int = add_student(client, class_id, last="Müller", first="Anna")
    ben: int = add_student(client, class_id, last="Keller", first="Ben")

    removed: Response = client.post(url="/api/students/remove", json={"ids": [anna, ben]})

    assert removed.status_code == 204
    assert client.get(url=f"/api/classes/{class_id}").json()["students"] == []


def test_removing_is_all_or_nothing(client: TestClient, engine: Engine) -> None:
    class_id: int = create_class(client)
    anna: int = add_student(client, class_id, last="Müller", first="Anna")
    ben: int = add_student(client, class_id, last="Keller", first="Ben")
    lea: int = add_student(client, class_id, last="Schneider", first="Lea")
    with engine.begin() as connection:  # stands in for exam tables, which come later
        connection.execute(
            statement=text(
                text="CREATE TABLE exam_data "
                "(id INTEGER PRIMARY KEY, student_id REFERENCES student)"
            )
        )
        for student_id in (anna, lea):  # Anna and Lea have exam data, Ben doesn't
            connection.execute(
                statement=text(text=f"INSERT INTO exam_data (student_id) VALUES ({student_id})")
            )

    response: Response = client.post(url="/api/students/remove", json={"ids": [anna, ben, lea]})

    assert response.status_code == 409
    assert response.json()["code"] == "student_has_exam_data"
    assert response.json()["ids"] == [anna, lea]  # all blocking students, not only the first
    assert len(client.get(url=f"/api/classes/{class_id}").json()["students"]) == 3


def test_archived_classes_are_hidden_and_read_only(client: TestClient) -> None:
    old: int = create_class(client, name="INF21a")
    current: int = create_class(client, name="INF23a")
    anna: int = add_student(client, class_id=old, last="Müller", first="Anna")

    client.post(url="/api/classes/archive", json={"ids": [old]})
    active: Any = client.get(url="/api/classes").json()
    archived: Any = client.get(url="/api/classes", params={"archived": True}).json()
    rename: Response = client.put(url=f"/api/classes/{old}", json={"name": "INF21b"})
    leave: Response = client.post(url="/api/students/leave", json={"ids": [anna]})
    add: Response = client.post(
        url=f"/api/classes/{old}/students", json={"last_name": "Keller", "first_name": "Ben"}
    )

    assert [c["id"] for c in active] == [current]
    assert [(c["id"], c["archived_at"] is not None) for c in archived] == [(old, True)]
    for refused in (rename, leave, add):
        assert (refused.status_code, refused.json()["code"]) == (409, "class_archived")

    client.post(url="/api/classes/unarchive", json={"ids": [old]})
    assert client.put(url=f"/api/classes/{old}", json={"name": "INF21b"}).status_code == 200


def test_import_preview_saves_nothing_then_import_adds(client: TestClient) -> None:
    class_id: int = create_class(client)
    add_student(client, class_id, last="Keller", first="Ben")
    pasted = "Müller, Anna\nKeller, Ben\nnot a name"

    preview: Response = client.post(
        url=f"/api/classes/{class_id}/students/import", json={"text": pasted}
    )
    students_after_preview: Any = client.get(url=f"/api/classes/{class_id}").json()["students"]
    imported: Response = client.post(
        url=f"/api/classes/{class_id}/students/import", json={"text": pasted, "dry_run": False}
    )

    assert [s["last_name"] for s in preview.json()["students"]] == ["Müller"]
    assert [p["reason"] for p in preview.json()["problems"]] == ["already_in_class", "format"]
    assert len(students_after_preview) == 1
    assert imported.json()["created"] == 1
    assert len(client.get(url=f"/api/classes/{class_id}").json()["students"]) == 2


def test_every_change_is_audited_with_its_class(client: TestClient, engine: Engine) -> None:
    class_id: int = create_class(client)
    client.put(url=f"/api/classes/{class_id}", json={"name": "INF23b"})
    student_id: int = add_student(client, class_id, last="Müller", first="Anna")
    client.post(url="/api/students/leave", json={"ids": [student_id]})
    client.post(url="/api/students/remove", json={"ids": [student_id]})
    client.post(url="/api/classes/archive", json={"ids": [class_id]})

    with Session(bind=engine) as session:
        events: Sequence[AuditEvent] = session.scalars(
            statement=select(AuditEvent).order_by(AuditEvent.id)
        ).all()

    assert [(e.entity_type, e.action) for e in events] == [
        ("school_class", "created"),
        ("school_class", "renamed"),
        ("student", "created"),
        ("student", "left"),
        ("student", "deleted"),
        ("school_class", "archived"),
    ]
    assert {e.class_id for e in events} == {class_id}
    assert events[1].payload == {"name": {"from": "INF23a", "to": "INF23b"}}


def test_deleting_a_class_deletes_its_students_and_audit_events(
    client: TestClient, engine: Engine
) -> None:
    class_id: int = create_class(client)
    add_student(client, class_id, last="Müller", first="Anna")

    with engine.begin() as connection:  # permanent deletion comes with the trash (M14)
        connection.execute(statement=text(text=f"DELETE FROM school_class WHERE id = {class_id}"))
        remaining: list[Any | None] = [
            connection.execute(statement=text(text=f"SELECT count(*) FROM {table}")).scalar()
            for table in ("student", "audit_event")
        ]

    assert remaining == [0, 0]
