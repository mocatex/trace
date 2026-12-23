"""Exercises and their rubric drafts through the API (M2.2b)."""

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
    rubric_for,
)
from trace_app.db.engine import create_session_factory
from trace_app.db.models.audit import AuditEvent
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


@pytest.fixture
def form_id(client: TestClient, exam_id: int) -> int:
    form: Any = client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]
    return new_id(created=form)


def url(exercise: Any, path: str = "") -> str:  # noqa: ANN401 -- JSON
    return f"/api/exercises/{exercise['id']}{path}"


def edit_body(exercise: Any, **changes: object) -> dict[str, object]:  # noqa: ANN401 -- JSON
    fields = ("label", "title", "task", "max_points", "point_step", "sample_solution")
    return {key: exercise[key] for key in fields} | changes


def codes(exercise: Any) -> list[str]:  # noqa: ANN401 -- JSON
    return [p["code"] for p in exercise["rubric_problems"]]


def test_a_new_exercise_starts_with_a_rubric_draft(client: TestClient, form_id: int) -> None:
    exercise: Any = create_exercise(client, form_id, points=4, task="Schreibe eine Schleife.")
    assert (exercise["label"], exercise["position"], exercise["point_step"]) == ("1", 1, 0.5)
    assert (exercise["form_id"], exercise["title"]) == (form_id, None)
    assert (exercise["rubric_ready"], exercise["has_draft"]) == (False, True)
    assert codes(exercise) == ["no_criteria"]
    [draft] = exercise["rubric_versions"]
    assert (draft["version"], draft["origin"], draft["confirmed_at"]) == (1, "structured", None)
    assert "nur einmal abgezogen" in draft["rubric"]["follow_on_errors"]  # a German exam


def test_labels_are_suggested_and_unique_in_the_form(client: TestClient, form_id: int) -> None:
    create_exercise(client, form_id)
    create_exercise(client, form_id, label="2a")
    assert create_exercise(client, form_id)["label"] == "3"  # 2a belongs to exercise 2
    taken: Response = client.post(
        url=f"/api/forms/{form_id}/exercises", json={"max_points": 2, "label": "2A"}
    )
    assert (taken.status_code, taken.json()["code"]) == (409, "exercise_label_taken")


def test_the_label_suggestion_is_the_next_number(client: TestClient, form_id: int) -> None:
    suggestion: str = f"/api/forms/{form_id}/exercise-label-suggestion"
    assert client.get(url=suggestion).json() == {"label": "1"}
    create_exercise(client, form_id, label="1")
    create_exercise(client, form_id, label="2a")
    create_exercise(client, form_id, label="Bonus")
    assert client.get(url=suggestion).json() == {"label": "3"}
    assert client.get(url="/api/forms/999/exercise-label-suggestion").status_code == 404


def test_the_title_is_optional_and_trimmed(client: TestClient, form_id: int) -> None:
    exercise: Any = create_exercise(client, form_id, title="  Schleifen   mit  for ")
    assert exercise["title"] == "Schleifen mit for"
    cleared: Any = client.put(url=url(exercise), json=edit_body(exercise, title="  ")).json()
    assert cleared["title"] is None
    too_long: Response = client.put(url=url(exercise), json=edit_body(exercise, title="x" * 81))
    assert too_long.status_code == 422


def test_task_and_solution_come_as_html_and_as_a_plain_start(
    client: TestClient, form_id: int, exam_id: int
) -> None:
    exercise: Any = create_exercise(
        client,
        form_id,
        task="Schreibe **eine** Methode `summe`:\n\n```java\nint summe() {}\n```",
        sample_solution="$x^2$ <b>fett?</b>",
    )
    assert exercise["exam_id"] == exam_id
    assert exercise["task_html"].startswith("<p>Schreibe <strong>eine</strong> Methode")
    assert '<span class="tok-kt">int</span>' in exercise["task_html"]  # colored Java
    assert exercise["sample_solution_html"] == (
        '<p><span class="math inline">x^2</span> &lt;b&gt;fett?&lt;/b&gt;</p>\n'
    )
    [summary] = client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]["exercises"]
    assert summary["task_start"] == "Schreibe eine Methode summe:"


def test_points_must_fit_the_step(client: TestClient, form_id: int) -> None:
    response: Response = client.post(
        url=f"/api/forms/{form_id}/exercises", json={"max_points": 4.25}
    )
    assert (response.status_code, response.json()["code"]) == (409, "max_points_off_step")
    fine: Any = create_exercise(client, form_id, points=4.25, point_step=0.25)
    assert (fine["max_points"], fine["point_step"]) == (4.25, 0.25)


def test_a_draft_is_saved_unfinished_and_confirmed_when_complete(
    client: TestClient, exam_id: int, form_id: int
) -> None:
    exercise: Any = create_exercise(client, form_id, points=4)
    unfinished: Any = client.put(
        url=url(exercise, "/rubric-draft"),
        json={"criteria": [{"id": "setup", "description": "Set up", "max_points": 3}]},
    ).json()
    assert [(p["code"], p["points"]) for p in unfinished["rubric_problems"]] == [
        ("points_dont_add_up", 3.0)
    ]
    refused: Response = client.post(url=url(exercise, "/rubric-draft/confirm"))
    assert (refused.status_code, refused.json()["code"]) == (409, "rubric_has_problems")

    client.put(url=url(exercise, "/rubric-draft"), json=rubric_for(points=4))
    confirmed: Any = client.post(url=url(exercise, "/rubric-draft/confirm")).json()
    assert (confirmed["rubric_ready"], confirmed["has_draft"], codes(confirmed)) == (
        True,
        False,
        [],
    )
    assert confirmed["rubric_versions"][0]["confirmed_at"] is not None
    summary: Any = client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]["exercises"]
    assert [(e["label"], e["rubric_ready"]) for e in summary] == [("1", True)]
    again: Response = client.post(url=url(exercise, "/rubric-draft/confirm"))
    assert (again.status_code, again.json()["code"]) == (404, "rubric_draft_not_found")


def test_editing_a_confirmed_rubric_starts_the_next_version(
    client: TestClient, form_id: int
) -> None:
    exercise: Any = create_exercise(client, form_id, points=4)
    only: Response = client.post(url=url(exercise, "/rubric-draft/discard"))
    assert (only.status_code, only.json()["code"]) == (409, "rubric_draft_is_only_version")
    client.put(url=url(exercise, "/rubric-draft"), json=rubric_for(points=4))
    client.post(url=url(exercise, "/rubric-draft/confirm"))

    changed: Any = client.put(
        url=url(exercise, "/rubric-draft"), json=rubric_for(points=4) | {"notes": "v2"}
    ).json()
    assert [(v["version"], v["confirmed_at"] is None) for v in changed["rubric_versions"]] == [
        (1, False),
        (2, True),
    ]
    assert changed["rubric_ready"]  # grading would still use version 1
    discarded: Any = client.post(url=url(exercise, "/rubric-draft/discard")).json()
    assert [v["version"] for v in discarded["rubric_versions"]] == [1]
    none_left: Response = client.post(url=url(exercise, "/rubric-draft/discard"))
    assert none_left.status_code == 404


def test_new_points_that_break_the_rubric_start_a_draft(client: TestClient, form_id: int) -> None:
    exercise: Any = create_exercise(client, form_id, points=4)
    client.put(url=url(exercise, "/rubric-draft"), json=rubric_for(points=4))
    exercise = client.post(url=url(exercise, "/rubric-draft/confirm")).json()

    renamed: Any = client.put(url=url(exercise), json=edit_body(exercise, label="1a")).json()
    assert (renamed["label"], renamed["has_draft"]) == ("1a", False)  # rubric still fits
    more: Any = client.put(url=url(exercise), json=edit_body(renamed, max_points=5)).json()
    assert (more["rubric_ready"], more["has_draft"]) == (False, True)
    assert [(p["code"], p["points"]) for p in more["rubric_problems"]] == [
        ("points_dont_add_up", 4.0)
    ]
    draft: Any = more["rubric_versions"][-1]
    assert (draft["version"], draft["rubric"]) == (2, more["rubric_versions"][0]["rubric"])

    client.put(url=url(exercise, "/rubric-draft"), json=rubric_for(points=5))
    fixed: Any = client.post(url=url(exercise, "/rubric-draft/confirm")).json()
    assert fixed["rubric_ready"]


def test_reorder_keeps_the_labels(client: TestClient, exam_id: int, form_id: int) -> None:
    ids: list[int] = [create_exercise(client, form_id)["id"] for _ in range(3)]
    missing: Response = client.post(
        url=f"/api/forms/{form_id}/exercise-order", json={"ids": ids[:2]}
    )
    assert (missing.status_code, missing.json()["code"]) == (409, "exercise_order_mismatch")
    reordered: Response = client.post(
        url=f"/api/forms/{form_id}/exercise-order", json={"ids": [ids[2], ids[0], ids[1]]}
    )
    assert reordered.status_code == 204
    form: Any = client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]
    assert [e["label"] for e in form["exercises"]] == ["3", "1", "2"]


def test_deleting_exercises_updates_the_total(
    client: TestClient, exam_id: int, form_id: int
) -> None:
    first: Any = create_exercise(client, form_id, points=4)
    create_exercise(client, form_id, points=6)
    deleted: Response = client.post(url="/api/exercises/delete", json={"ids": [first["id"]]})
    assert deleted.status_code == 204
    form: Any = client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]
    assert (form["total"], [e["label"] for e in form["exercises"]]) == (6.0, ["2"])
    assert client.get(url=url(first)).status_code == 404


def test_the_exercise_list_locks_with_the_scans_and_the_content_with_grading(
    client: TestClient, session: Session, form_id: int
) -> None:
    exercise: Any = create_exercise(client, form_id)
    other: Any = create_exercise(client, form_id)
    session.execute(statement=update(table=Exam).values(status="ingest"))
    session.commit()
    for response in (
        client.post(url=f"/api/forms/{form_id}/exercises", json={"max_points": 2}),
        client.post(url="/api/exercises/delete", json={"ids": [exercise["id"]]}),
        client.post(
            url=f"/api/forms/{form_id}/exercise-order", json={"ids": [other["id"], exercise["id"]]}
        ),
    ):
        assert (response.status_code, response.json()["code"]) == (409, "exam_structure_locked")
    for response in (
        client.put(url=url(exercise), json=edit_body(exercise, task="Neu", max_points=5)),
        client.put(url=url(exercise, "/rubric-draft"), json=rubric_for(points=5)),
        client.post(url=url(exercise, "/rubric-draft/confirm")),
    ):
        assert response.status_code == 200

    session.execute(statement=update(table=Exam).values(status="grading"))
    session.commit()
    for response in (
        client.put(url=url(exercise), json=edit_body(exercise, label="X")),
        client.put(url=url(exercise, "/rubric-draft"), json=rubric_for(points=4)),
    ):
        assert (response.status_code, response.json()["code"]) == (409, "exam_locked")


def test_audit_events_skip_draft_saves_and_long_texts(
    client: TestClient, session: Session, form_id: int
) -> None:
    exercise: Any = create_exercise(client, form_id, points=4)
    for notes in ("a", "ab", "abc"):  # typing
        client.put(url=url(exercise, "/rubric-draft"), json=rubric_for(points=4) | {"notes": notes})
    client.post(url=url(exercise, "/rubric-draft/confirm"))
    client.put(url=url(exercise), json=edit_body(exercise, task="A long task …", max_points=5))

    events: list[AuditEvent] = list(
        session.scalars(
            statement=select(AuditEvent)
            .where(AuditEvent.entity_type.in_(other=["exercise", "rubric_version"]))
            .order_by(AuditEvent.id)
        )
    )
    assert [(e.entity_type, e.action) for e in events] == [
        ("exercise", "created"),
        ("rubric_version", "draft_started"),
        ("rubric_version", "confirmed"),
        ("exercise", "edited"),
        ("rubric_version", "draft_started"),  # 5 points no longer fit the rubric
    ]
    assert events[3].payload == {
        "max_points": {"from": 4.0, "to": 5.0},
        "texts_changed": ["task"],
    }
