"""Small helpers shared by the API tests: create things through the API, return their id."""

from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response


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


def create_module(client: TestClient, code: str = "m319", name: str | None = None) -> int:
    response: Response = client.post(url="/api/modules", json={"code": code, "name": name})
    assert response.status_code == 201
    return new_id(created=response.json())


def create_course(client: TestClient, class_id: int, module_id: int, term: str) -> int:
    response: Response = client.post(
        url=f"/api/classes/{class_id}/courses", json={"module_id": module_id, "term": term}
    )
    assert response.status_code == 201
    return new_id(created=response.json())


def create_exam(
    client: TestClient, course_id: int, title: str = "Test 1", code: str | None = None
) -> int:
    response: Response = client.post(
        url=f"/api/courses/{course_id}/exams",
        json={"title": title, "exam_date": "2026-11-03", "exam_code": code},
    )
    assert response.status_code == 201, response.json()
    return new_id(created=response.json())


def create_exercise(client: TestClient, form_id: int, points: float = 4, **fields: object) -> Any:  # noqa: ANN401 -- JSON
    response: Response = client.post(
        url=f"/api/forms/{form_id}/exercises", json={"max_points": points} | fields
    )
    assert response.status_code == 201, response.json()
    return response.json()


def rubric_for(points: float) -> dict[str, object]:
    """A rubric without problems for an exercise worth `points` (a multiple of 0.5, > 1)."""
    return {
        "criteria": [
            {"id": "setup", "description": "Set up correctly", "max_points": points - 1},
            {"id": "result", "description": "Correct result", "max_points": 1},
        ],
        "common_mistakes": [{"description": "Sign error", "criterion": "setup", "deduction": 0.5}],
    }
