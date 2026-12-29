"""Exams, variants and the defaults for new exams through the API (M2.2a)."""

from collections.abc import Iterator
from decimal import Decimal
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
    rubric_for,
)
from trace_app.db.base import utc_now
from trace_app.db.engine import create_session_factory
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam, Exercise
from trace_app.db.models.school_class import SchoolClass
from trace_app.domain.rubric import Rubric


@pytest.fixture
def session(client: TestClient, engine: Engine) -> Iterator[Session]:
    with create_session_factory(engine=engine)() as session:
        yield session


@pytest.fixture
def course_id(client: TestClient) -> int:
    return create_course(
        client, class_id=create_class(client), module_id=create_module(client), term="2026/27"
    )


def exam_json(client: TestClient, exam_id: int) -> Any:  # noqa: ANN401 -- JSON
    response: Response = client.get(url=f"/api/exams/{exam_id}")
    assert response.status_code == 200
    return response.json()


def edit_body(exam: Any, **changes: object) -> dict[str, object]:  # noqa: ANN401 -- JSON
    fields = (
        "title",
        "exam_date",
        "language",
        "exam_code",
        "settings",
        "grade_scale",
        "is_evaluation",
    )
    return {key: exam[key] for key in fields} | changes


def test_a_new_exam_is_a_class_exam_with_the_suggested_code(
    client: TestClient, course_id: int
) -> None:
    suggestion: Any = client.get(url=f"/api/courses/{course_id}/exam-code-suggestion").json()
    assert suggestion == {"code": "M319-INF23A-01"}

    exam: Any = exam_json(client, exam_id=create_exam(client, course_id))
    assert (exam["exam_code"], exam["mode"], exam["status"], exam["language"]) == (
        "M319-INF23A-01",
        "class",
        "setup",
        "de",
    )
    assert exam["forms"] == [
        {
            "id": exam["forms"][0]["id"],
            "kind": "class",
            "label": None,
            "marker_code": "M319-INF23A-01",
            "added_late": False,
            "in_preparation": False,
            "released": False,
            "total": 0.0,
            "exercises": [],
        }
    ]
    assert exam["settings"]["review_sample_percent"] == 5
    assert exam["grade_scale"] == {"kind": "swiss", "points_for_top_mark": None}
    next_one: Any = client.get(url=f"/api/courses/{course_id}/exam-code-suggestion").json()
    assert next_one == {"code": "M319-INF23A-02"}


def test_codes_are_checked_and_stored_in_capitals(client: TestClient, course_id: int) -> None:
    exam: Any = exam_json(client, exam_id=create_exam(client, course_id, code="m319-t1"))
    assert exam["exam_code"] == "M319-T1"
    for code, error in (("M319-T1", "exam_code_taken"), ("M319 T1", "exam_code_invalid")):
        response: Response = client.post(
            url=f"/api/courses/{course_id}/exams",
            json={"title": "Test", "exam_date": "2026-11-03", "exam_code": code},
        )
        assert (response.status_code, response.json()["code"]) == (409, error)


def test_new_exams_take_the_defaults_and_the_last_language(
    client: TestClient, course_id: int
) -> None:
    first: Any = exam_json(client, exam_id=create_exam(client, course_id))
    english: Response = client.put(
        url=f"/api/exams/{first['id']}", json=edit_body(first, language="en")
    )
    assert english.status_code == 200
    defaults: Any = client.get(url="/api/settings/exam-defaults").json()
    changed: Response = client.put(
        url="/api/settings/exam-defaults",
        json=defaults | {"review_sample_percent": 10, "show_sample_solution": True},
    )
    assert changed.status_code == 200

    second: Any = exam_json(client, exam_id=create_exam(client, course_id, title="Test 2"))
    assert second["language"] == "en"  # like the exam created last
    assert second["settings"]["review_sample_percent"] == 10
    assert second["settings"]["show_sample_solution"] is True
    assert exam_json(client, exam_id=first["id"])["settings"]["review_sample_percent"] == 5


def test_a_new_code_renames_the_marker_codes(client: TestClient, course_id: int) -> None:
    exam_id: int = create_exam(client, course_id)
    client.post(url=f"/api/exams/{exam_id}/variants", json={})
    exam: Any = exam_json(client, exam_id)
    edited: Response = client.put(
        url=f"/api/exams/{exam_id}", json=edit_body(exam, exam_code="T-1")
    )
    assert edited.status_code == 200
    assert [f["marker_code"] for f in edited.json()["forms"]] == ["T-1-A", "T-1-B"]


def test_the_code_locks_with_the_scans_and_everything_with_grading(
    client: TestClient, session: Session, course_id: int
) -> None:
    exam_id: int = create_exam(client, course_id)
    exam: Any = exam_json(client, exam_id)
    session.execute(statement=update(table=Exam).values(status="ingest"))
    session.commit()
    retitled: Response = client.put(url=f"/api/exams/{exam_id}", json=edit_body(exam, title="X"))
    assert retitled.status_code == 200
    recoded: Response = client.put(
        url=f"/api/exams/{exam_id}", json=edit_body(exam, title="X", exam_code="T-9")
    )
    assert (recoded.status_code, recoded.json()["code"]) == (409, "exam_structure_locked")
    variant: Response = client.post(url=f"/api/exams/{exam_id}/variants", json={})
    assert (variant.status_code, variant.json()["code"]) == (409, "exam_structure_locked")
    deleted: Response = client.post(url="/api/exams/delete", json={"ids": [exam_id]})
    assert (deleted.status_code, deleted.json()["code"]) == (409, "exam_not_deletable")

    session.execute(statement=update(table=Exam).values(status="grading"))
    session.commit()
    locked: Response = client.put(url=f"/api/exams/{exam_id}", json=edit_body(exam, title="Y"))
    assert (locked.status_code, locked.json()["code"]) == (409, "exam_locked")


def test_exams_of_archived_classes_dont_change(
    client: TestClient, session: Session, course_id: int
) -> None:
    exam_id: int = create_exam(client, course_id)
    exam: Any = exam_json(client, exam_id)
    session.execute(statement=update(table=SchoolClass).values(archived_at=utc_now()))
    session.commit()
    archived: Response = client.put(url=f"/api/exams/{exam_id}", json=edit_body(exam, title="X"))
    assert (archived.status_code, archived.json()["code"]) == (409, "class_archived")
    new: Response = client.post(
        url=f"/api/courses/{course_id}/exams", json={"title": "T", "exam_date": "2026-11-03"}
    )
    assert (new.status_code, new.json()["code"]) == (409, "class_archived")


def test_deleting_an_exam_keeps_its_deletion_in_the_class_log(
    client: TestClient, session: Session, course_id: int
) -> None:
    exam_id: int = create_exam(client, course_id)
    assert client.post(url="/api/exams/delete", json={"ids": [exam_id]}).status_code == 204
    assert client.get(url=f"/api/exams/{exam_id}").status_code == 404
    events: list[AuditEvent] = list(
        session.scalars(statement=select(AuditEvent).where(AuditEvent.entity_type == "exam"))
    )
    assert [(e.action, e.exam_id, e.class_id is not None) for e in events] == [
        ("deleted", None, True)  # "created" went with the exam
    ]


def test_add_variant_turns_a_class_exam_into_variants(
    client: TestClient, session: Session, course_id: int
) -> None:
    exam_id: int = create_exam(client, course_id)
    form_id: Any = exam_json(client, exam_id)["forms"][0]["id"]
    first: Any = create_exercise(client, form_id, points=4, task="Task 1", title="Loops")
    create_exercise(client, form_id, points=6.5, task="Task 2")
    client.put(url=f"/api/exercises/{first['id']}/rubric-draft", json=rubric_for(points=4))
    client.post(url=f"/api/exercises/{first['id']}/rubric-draft/confirm")

    response: Response = client.post(url=f"/api/exams/{exam_id}/variants", json={})
    assert response.status_code == 201
    exam: Any = response.json()
    assert exam["mode"] == "variants"
    assert [(f["kind"], f["label"], f["marker_code"], f["total"]) for f in exam["forms"]] == [
        ("variant", "A", "M319-INF23A-01-A", 10.5),
        ("variant", "B", "M319-INF23A-01-B", 10.5),
    ]
    copies: list[Exercise] = list(
        session.scalars(
            statement=select(Exercise).where(Exercise.form_id == exam["forms"][1]["id"])
        )
    )
    assert [(e.label, e.title, e.task, e.max_points) for e in copies] == [
        ("1", "Loops", "Task 1", Decimal(4)),
        ("2", None, "Task 2", Decimal("6.5")),
    ]
    # The latest rubric (here the confirmed one) as the copy's draft.
    assert [(v.version, v.confirmed_at) for v in copies[0].rubric_versions] == [(1, None)]
    copied: Rubric = Rubric.model_validate(obj=copies[0].rubric_versions[0].rubric)
    assert [c.id for c in copied.criteria] == ["setup", "result"]


def test_removing_variants_down_to_one_makes_a_class_exam(
    client: TestClient, course_id: int
) -> None:
    exam_id: int = create_exam(client, course_id)
    client.post(url=f"/api/exams/{exam_id}/variants", json={})
    forms: Any = client.post(url=f"/api/exams/{exam_id}/variants", json={}).json()["forms"]
    assert [f["label"] for f in forms] == ["A", "B", "C"]

    every: Response = client.post(url="/api/forms/delete", json={"ids": [f["id"] for f in forms]})
    assert (every.status_code, every.json()["code"]) == (409, "exam_needs_a_form")
    ids: list[int] = [forms[0]["id"], forms[2]["id"]]
    assert client.post(url="/api/forms/delete", json={"ids": ids}).status_code == 204
    exam: Any = exam_json(client, exam_id)
    assert exam["mode"] == "class"
    assert [(f["kind"], f["label"], f["marker_code"]) for f in exam["forms"]] == [
        ("class", None, "M319-INF23A-01")
    ]


def test_a_taken_variant_code_is_refused_before_anything_changes(
    client: TestClient, course_id: int
) -> None:
    create_exam(client, course_id, code="T-A")  # a class exam whose code is T's variant A
    exam_id: int = create_exam(client, course_id, code="T")
    response: Response = client.post(url=f"/api/exams/{exam_id}/variants", json={})
    assert (response.status_code, response.json()["code"]) == (409, "exam_code_taken")
    assert exam_json(client, exam_id)["mode"] == "class"


def test_variants_need_room_for_their_suffix(client: TestClient, course_id: int) -> None:
    exam_id: int = create_exam(client, course_id, code="A" * 20)
    response: Response = client.post(url=f"/api/exams/{exam_id}/variants", json={})
    assert (response.status_code, response.json()["code"]) == (409, "exam_code_invalid")


def test_exam_lists(client: TestClient, course_id: int) -> None:
    older: int = create_exam(client, course_id, title="Older")
    newer: Response = client.post(
        url=f"/api/courses/{course_id}/exams", json={"title": "Newer", "exam_date": "2027-01-15"}
    )
    listed: Any = client.get(url="/api/exams").json()
    assert [e["title"] for e in listed] == ["Newer", "Older"]
    assert listed[1]["id"] == older
    assert listed[0]["course"]["module"]["code"] == "m319"
    of_course: Any = client.get(url=f"/api/courses/{course_id}/exams").json()
    assert [e["id"] for e in of_course] == [newer.json()["id"], older]
    assert client.get(url="/api/exams", params={"archived": True}).json() == []


def test_lists_say_how_ready_an_exam_is(client: TestClient, course_id: int) -> None:
    exam_id: int = create_exam(client, course_id)

    def readiness() -> Any:  # noqa: ANN401 -- JSON
        [exam] = client.get(url=f"/api/courses/{course_id}/exams").json()
        return exam["exercise_count"], exam["open_rubrics"], exam["totals_differ"]

    assert readiness() == (0, 0, False)
    assert exam_json(client, exam_id)["empty_forms"] == 1
    form_id: Any = exam_json(client, exam_id)["forms"][0]["id"]
    exercise: Any = create_exercise(client, form_id, points=4)
    assert readiness() == (1, 1, False)
    client.put(url=f"/api/exercises/{exercise['id']}/rubric-draft", json=rubric_for(points=4))
    client.post(url=f"/api/exercises/{exercise['id']}/rubric-draft/confirm")
    assert readiness() == (1, 0, False)
    variant_b: Any = client.post(url=f"/api/exams/{exam_id}/variants", json={}).json()["forms"][1]
    assert readiness() == (2, 1, False)  # B's copied rubric is a draft
    create_exercise(client, variant_b["id"], points=2)
    assert readiness() == (3, 2, True)  # B: 6 points, A: 4
