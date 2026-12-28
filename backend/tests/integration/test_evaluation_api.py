"""Evaluation exams and the teacher's own points (M9 step 1)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from tests.helpers import (
    add_student,
    create_class,
    create_course,
    create_exam,
    create_exercise,
    create_module,
    new_id,
)

type Json = Any


class Setup:
    def __init__(self, client: TestClient) -> None:
        self.class_id: int = create_class(client)
        self.anna: int = add_student(client, self.class_id, last="Müller", first="Anna")
        self.ben: int = add_student(client, self.class_id, last="Keller", first="Ben")
        self.course_id: int = create_course(
            client, self.class_id, create_module(client), term="2025/26"
        )
        response: Response = client.post(
            url=f"/api/courses/{self.course_id}/exams",
            json={"title": "Alt", "exam_date": "2026-03-01", "is_evaluation": True},
        )
        assert response.status_code == 201, response.json()
        self.exam: Json = response.json()
        self.exam_id: int = new_id(created=self.exam)
        form_id: int = new_id(created=self.exam["forms"][0])
        self.first: int = create_exercise(client, form_id, points=4)["id"]
        self.second: int = create_exercise(client, form_id, points=2)["id"]


@pytest.fixture
def setup(client: TestClient) -> Setup:
    return Setup(client)


def read_file(client: TestClient, exam_id: int, text: str) -> Response:
    return client.post(
        url=f"/api/exams/{exam_id}/reference-points/file",
        files={"file": ("points.csv", text.encode("cp1252"), "text/csv")},
    )


def test_an_exam_can_be_an_evaluation_exam_until_grading(client: TestClient, setup: Setup) -> None:
    assert setup.exam["is_evaluation"] is True
    body: Json = {
        key: setup.exam[key]
        for key in ("title", "exam_date", "language", "exam_code", "settings", "grade_scale")
    }
    edited: Response = client.put(
        url=f"/api/exams/{setup.exam['id']}", json=body | {"is_evaluation": False}
    )
    assert edited.status_code == 200
    assert edited.json()["is_evaluation"] is False
    points: Response = client.get(url=f"/api/exams/{setup.exam['id']}/reference-points")
    assert points.status_code == 409
    assert points.json()["code"] == "not_evaluation_exam"


def test_the_template_lists_the_class_and_the_exercises(client: TestClient, setup: Setup) -> None:
    response: Response = client.get(url=f"/api/exams/{setup.exam['id']}/reference-points/template")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.text == "﻿Nachname;Vorname;1;2\r\nKeller;Ben;;\r\nMüller;Anna;;\r\n"


def test_a_file_is_read_and_matched_by_name_then_saved(client: TestClient, setup: Setup) -> None:
    exam_id: int = setup.exam_id
    found: Response = read_file(
        client, exam_id, "Name;1;2;Note\nAnna;3,5;2;5.5\nKeler Ben;4;;5\nZoe Stern;1;1;3\n"
    )
    assert found.status_code == 200, found.json()
    rows: Json = found.json()["rows"]
    assert [(r["name"], r["student_id"], r["sure"]) for r in rows] == [
        ("Anna", setup.anna, True),
        ("Keler Ben", setup.ben, True),
        ("Zoe Stern", None, False),  # not in the class
    ]
    assert found.json()["ignored"] == ["Note"]
    assert client.get(url=f"/api/exams/{exam_id}/reference-points").json() == []  # not yet

    saved: Response = client.put(
        url=f"/api/exams/{exam_id}/reference-points",
        json={
            "students": [
                {"student_id": setup.anna, "points": rows[0]["points"]},
                {"student_id": setup.ben, "points": rows[1]["points"]},
            ]
        },
    )
    assert saved.status_code == 200, saved.json()
    assert sorted(saved.json(), key=lambda s: s["student_id"]) == [
        {"student_id": setup.anna, "points": {str(setup.first): 3.5, str(setup.second): 2.0}},
        {"student_id": setup.ben, "points": {str(setup.first): 4.0}},
    ]
    template: str = client.get(url=f"/api/exams/{exam_id}/reference-points/template").text
    assert "Keller;Ben;4;\r\nMüller;Anna;3.5;2\r\n" in template  # filled in again


def test_saving_checks_students_exercises_and_points(client: TestClient, setup: Setup) -> None:
    exam_id: int = setup.exam_id
    other: int = add_student(client, create_class(client, name="INF23b"), last="X", first="Y")

    def save(student_id: int, points: dict[int, float]) -> Json:
        response: Response = client.put(
            url=f"/api/exams/{exam_id}/reference-points",
            json={"students": [{"student_id": student_id, "points": points}]},
        )
        assert response.status_code == 409
        return response.json()["code"]

    assert save(other, {setup.first: 1}) == "points_student_not_in_class"
    assert save(setup.anna, {setup.first + 100: 1}) == "exercise_not_in_exam"
    assert save(setup.anna, {setup.second: 3}) == "points_above_maximum"
    twice: Response = client.put(
        url=f"/api/exams/{exam_id}/reference-points",
        json={"students": [{"student_id": setup.anna, "points": {}}] * 2},
    )
    assert twice.status_code == 422  # each student at most once


def test_problems_in_the_file_are_listed(client: TestClient, setup: Setup) -> None:
    found: Json = read_file(client, setup.exam["id"], "Name;1\nAnna;9\n").json()
    assert found["rows"] == []
    assert found["problems"] == [
        {"line": 2, "reason": "too_many_points", "column": "1", "text": "9"}
    ]
    assert found["missing"] == ["2"]


def test_points_can_be_deleted_and_keep_their_students(client: TestClient, setup: Setup) -> None:
    exam_id: int = setup.exam_id
    client.put(
        url=f"/api/exams/{exam_id}/reference-points",
        json={"students": [{"student_id": setup.anna, "points": {setup.first: 1}}]},
    )
    refused: Response = client.post(url="/api/students/remove", json={"ids": [setup.anna]})
    assert refused.status_code == 409  # exam data: mark as left instead
    deleted: Response = client.delete(url=f"/api/exams/{exam_id}/reference-points")
    assert deleted.status_code == 204
    assert client.get(url=f"/api/exams/{exam_id}/reference-points").json() == []


def test_a_copy_is_a_normal_exam(client: TestClient, setup: Setup) -> None:
    copied: Response = client.post(
        url=f"/api/exams/{setup.exam['id']}/copy",
        json={"course_id": setup.course_id, "title": "Neu", "exam_date": "2027-03-01"},
    )
    assert copied.status_code == 201, copied.json()
    assert copied.json()["is_evaluation"] is False
    assert create_exam(client, setup.course_id, title="Normal") > 0
