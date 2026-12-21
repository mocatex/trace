"""Classes and students through the API, on a real (temporary) database."""

from collections.abc import Iterator, Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2._models import Response
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from trace_app.config import Settings
from trace_app.db.engine import create_db_engine
from trace_app.db.models.audit import AuditEvent
from trace_app.storage.data_dir import DataDir


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    """A second connection to the app's database, to look at what the API stored.

    It connects only when first used; tests that use it also use `client`, which has
    created the database by then.
    """
    engine: Engine = create_db_engine(path=DataDir(root=settings.data_dir).database)
    yield engine
    engine.dispose()


def new_id(created: dict[str, object]) -> int:
    id_: object = created["id"]
    assert isinstance(id_, int)
    return id_


def create_class(client: TestClient, name: str = "INF23a") -> int:
    response: Response = client.post(url="/api/classes", json={"name": name})
    assert response.status_code == 201
    return new_id(created=response.json())


def add_student(client: TestClient, class_id: int, last: str, first: str) -> int:
    response: Response = client.post(
        url=f"/api/classes/{class_id}/students", json={"last_name": last, "first_name": first}
    )
    assert response.status_code == 201
    return new_id(created=response.json())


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

    assert (
        client.put(url=f"/api/classes/{class_id}", json={"name": "INF23c"}).json()["name"]
        == "INF23c"
    )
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
        json={"last_name": "Müller", "first_name": "Anna", "student_number": " 1042 "},
    )

    assert response.json()["last_name"] == "Müller"
    assert response.json()["student_number"] == "1042"


def test_leaving_and_rejoining(client: TestClient) -> None:
    class_id: int = create_class(client)
    student_id: int = add_student(client, class_id, last="Müller", first="Anna")

    left: Any = client.post(url=f"/api/students/{student_id}/leave").json()
    count_while_left: Any = client.get(url="/api/classes").json()[0]["student_count"]
    rejoined: Any = client.post(url=f"/api/students/{student_id}/rejoin").json()

    assert left["left_at"] is not None
    assert count_while_left == 0
    assert rejoined["left_at"] is None


def test_remove_student_without_exam_data(client: TestClient) -> None:
    class_id: int = create_class(client)
    student_id: int = add_student(client, class_id, last="Müller", first="Anna")

    assert client.delete(url=f"/api/students/{student_id}").status_code == 204
    assert client.get(url=f"/api/classes/{class_id}").json()["students"] == []


def test_student_with_exam_data_cannot_be_removed(client: TestClient, engine: Engine) -> None:
    class_id: int = create_class(client)
    student_id: int = add_student(client, class_id, last="Müller", first="Anna")
    with engine.begin() as connection:  # stands in for exam tables, which come later
        connection.execute(
            statement=text(
                text="CREATE TABLE exam_data "
                "(id INTEGER PRIMARY KEY, student_id REFERENCES student)"
            )
        )
        connection.execute(
            statement=text(text=f"INSERT INTO exam_data (student_id) VALUES ({student_id})")
        )

    response: Response = client.delete(url=f"/api/students/{student_id}")

    assert response.status_code == 409
    assert response.json()["code"] == "student_has_exam_data"
    assert len(client.get(url=f"/api/classes/{class_id}").json()["students"]) == 1


def test_import_preview_saves_nothing_then_import_adds(client: TestClient) -> None:
    class_id: int = create_class(client)
    add_student(client, class_id, "Keller", first="Ben")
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
    client.post(url=f"/api/students/{student_id}/leave")
    client.delete(url=f"/api/students/{student_id}")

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
    ]
    assert {e.class_id for e in events} == {class_id}
    assert events[1].payload == {"from": "INF23a", "to": "INF23b"}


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
