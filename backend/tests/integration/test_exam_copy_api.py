"""Copying an exam into a course, to reuse it (M2.5)."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from tests.helpers import (
    create_class,
    create_course,
    create_exam,
    create_exercise,
    create_module,
    new_id,
    picture,
    rubric_for,
)
from trace_app.db.engine import create_session_factory
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam

type Json = dict[str, Any]
"""An answer of the API."""


@pytest.fixture
def session(client: TestClient, engine: Engine) -> Iterator[Session]:
    with create_session_factory(engine=engine)() as session:
        yield session


@pytest.fixture
def module_id(client: TestClient) -> int:
    return create_module(client, code="m319")


@pytest.fixture
def last_year(client: TestClient, module_id: int) -> int:
    """INF22a's m319 course of last year."""
    return create_course(
        client, class_id=create_class(client, name="INF22a"), module_id=module_id, term="2025/26"
    )


@pytest.fixture
def this_year(client: TestClient, module_id: int) -> int:
    """INF23a's m319 course of this year."""
    return create_course(
        client, class_id=create_class(client, name="INF23a"), module_id=module_id, term="2026/27"
    )


@pytest.fixture
def source(client: TestClient, last_year: int) -> Json:
    """Last year's final exam: settings changed, one exercise with a confirmed rubric and a
    figure, one with a draft."""
    exam_id: int = create_exam(client, last_year, title="Schlussprüfung")
    exam: Json = client.get(url=f"/api/exams/{exam_id}").json()
    edited: Response = client.put(
        url=f"/api/exams/{exam_id}",
        json={
            "title": exam["title"],
            "exam_date": exam["exam_date"],
            "language": "en",
            "exam_code": exam["exam_code"],
            "settings": exam["settings"] | {"review_sample_percent": 10},
            "grade_scale": {"points_for_top_mark": 7},
            "is_evaluation": True,
        },
    )
    assert edited.status_code == 200, edited.json()
    form_id: int = new_id(created=exam["forms"][0])
    first: Json = create_exercise(client, form_id, points=4, title="ERD", task="![](figure:erd)")
    client.put(url=f"/api/exercises/{first['id']}/rubric-draft", json=rubric_for(points=4))
    assert client.post(url=f"/api/exercises/{first['id']}/rubric-draft/confirm").status_code == 200
    added: Response = client.post(
        url=f"/api/exercises/{first['id']}/figures",
        files={"file": ("erd.png", picture(), "image/png")},
        data={"origin": "upload"},
    )
    assert added.status_code == 201, added.json()
    create_exercise(client, form_id, points=3)  # its rubric: an unfinished draft
    return client.get(url=f"/api/exams/{exam_id}").json()


def copy(client: TestClient, exam_id: int, course_id: int, **fields: object) -> Response:
    return client.post(
        url=f"/api/exams/{exam_id}/copy",
        json={"course_id": course_id, "title": "Schlussprüfung", "exam_date": "2027-06-15"}
        | fields,
    )


def exercise(client: TestClient, exercise_id: int) -> Json:
    return client.get(url=f"/api/exercises/{exercise_id}").json()


def test_a_copy_is_a_new_exam_in_setup_with_everything_but_confirmed_rubrics(
    client: TestClient, source: Json, this_year: int
) -> None:
    response: Response = copy(client, exam_id=source["id"], course_id=this_year)

    assert response.status_code == 201, response.json()
    exam: Json = response.json()
    assert (exam["course"]["id"], exam["status"], exam["exam_code"], exam["exam_date"]) == (
        this_year,
        "setup",
        "M319-INF23A-01",  # the suggestion for the new course
        "2027-06-15",
    )
    assert exam["copied_from"] == {
        "id": source["id"],
        "title": "Schlussprüfung",
        "exam_code": "M319-INF22A-01",
    }
    assert exam["language"] == "en"  # the source's, not the exam created last
    assert exam["settings"] == source["settings"]
    assert exam["grade_scale"] == source["grade_scale"]
    assert exam["grade_scale"]["points_for_top_mark"] == 7
    [form] = exam["forms"]
    assert (form["kind"], form["marker_code"], form["total"]) == ("class", "M319-INF23A-01", 7)
    assert [(e["label"], e["title"]) for e in form["exercises"]] == [("1", "ERD"), ("2", None)]

    first: Json = exercise(client, exercise_id=form["exercises"][0]["id"])
    original: Json = exercise(client, exercise_id=source["forms"][0]["exercises"][0]["id"])
    assert first["id"] != original["id"]
    assert (first["task"], first["max_points"]) == ("![](figure:erd)", 4)
    assert [v["version"] for v in first["rubric_versions"]] == [1]
    assert first["rubric_versions"][0]["confirmed_at"] is None  # to be looked at again
    assert first["rubric_versions"][0]["rubric"] == original["rubric_versions"][0]["rubric"]
    assert not first["rubric_ready"]
    assert [f["file_name"] for f in first["figures"]] == [  # the same picture, shared
        f["file_name"] for f in original["figures"]
    ]
    assert exam["open_rubrics"] == 2


def test_the_source_is_unchanged(client: TestClient, source: Json, this_year: int) -> None:
    copied: Json = copy(client, exam_id=source["id"], course_id=this_year).json()
    first: Json = exercise(client, exercise_id=copied["forms"][0]["exercises"][0]["id"])
    client.put(
        url=f"/api/exercises/{first['id']}",
        json={
            "label": "1",
            "title": "Neu",
            "task": "Neu",
            "max_points": 4,
            "point_step": 0.5,
            "sample_solution": "",
        },
    )

    assert client.get(url=f"/api/exams/{source['id']}").json() == source


def test_variants_are_copied_with_codes_for_the_new_exam(
    client: TestClient, source: Json, this_year: int
) -> None:
    client.post(url=f"/api/exams/{source['id']}/variants", json={})

    exam: Json = copy(client, exam_id=source["id"], course_id=this_year).json()

    assert exam["mode"] == "variants"
    assert [(f["label"], f["marker_code"]) for f in exam["forms"]] == [
        ("A", "M319-INF23A-01-A"),
        ("B", "M319-INF23A-01-B"),
    ]
    assert [len(f["exercises"]) for f in exam["forms"]] == [2, 2]


def test_exams_past_setup_and_of_archived_classes_can_be_copied(
    client: TestClient, session: Session, source: Json, last_year: int, this_year: int
) -> None:
    session.execute(statement=update(table=Exam).values(status="final"))
    session.commit()
    class_id: int = new_id(
        created=client.get(url=f"/api/courses/{last_year}").json()["school_class"]
    )
    client.post(url="/api/classes/archive", json={"ids": [class_id]})

    response: Response = copy(client, exam_id=source["id"], course_id=this_year)

    assert response.status_code == 201, response.json()
    assert response.json()["status"] == "setup"


def test_into_the_same_course_too(client: TestClient, source: Json, last_year: int) -> None:
    response: Response = copy(
        client, exam_id=source["id"], course_id=last_year, title="Nachprüfung"
    )

    assert response.status_code == 201, response.json()
    assert response.json()["exam_code"] == "M319-INF22A-02"


def test_not_into_a_course_of_an_archived_class(
    client: TestClient, source: Json, this_year: int
) -> None:
    class_id: int = new_id(
        created=client.get(url=f"/api/courses/{this_year}").json()["school_class"]
    )
    client.post(url="/api/classes/archive", json={"ids": [class_id]})

    response: Response = copy(client, exam_id=source["id"], course_id=this_year)

    assert response.status_code == 409
    assert response.json()["code"] == "class_archived"


def test_a_chosen_code_is_checked(client: TestClient, source: Json, this_year: int) -> None:
    taken: Response = copy(
        client, exam_id=source["id"], course_id=this_year, exam_code=source["exam_code"]
    )
    invalid: Response = copy(client, exam_id=source["id"], course_id=this_year, exam_code="A B")
    chosen: Response = copy(client, exam_id=source["id"], course_id=this_year, exam_code="fin-27")

    assert (taken.status_code, taken.json()["code"]) == (409, "exam_code_taken")
    assert (invalid.status_code, invalid.json()["code"]) == (409, "exam_code_invalid")
    assert chosen.json()["exam_code"] == "FIN-27"


def test_unknown_exam_or_course(client: TestClient, source: Json, this_year: int) -> None:
    assert copy(client, exam_id=999, course_id=this_year).status_code == 404
    assert copy(client, exam_id=source["id"], course_id=999).status_code == 404


def test_the_copy_forgets_a_deleted_source(
    client: TestClient, source: Json, this_year: int
) -> None:
    copied: Json = copy(client, exam_id=source["id"], course_id=this_year).json()

    deleted: Response = client.post(url="/api/exams/delete", json={"ids": [source["id"]]})

    assert deleted.status_code == 204
    assert client.get(url=f"/api/exams/{copied['id']}").json()["copied_from"] is None


def test_copying_is_recorded(
    client: TestClient, session: Session, source: Json, this_year: int
) -> None:
    copied: Json = copy(client, exam_id=source["id"], course_id=this_year).json()

    event: AuditEvent = session.scalars(
        statement=select(AuditEvent).where(
            AuditEvent.entity_type == "exam", AuditEvent.entity_id == copied["id"]
        )
    ).one()
    assert (event.action, event.payload) == (
        "created",
        {"title": "Schlussprüfung", "code": "M319-INF23A-01", "copied_from": "M319-INF22A-01"},
    )
