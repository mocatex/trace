"""Small helpers shared by the API tests: create things through the API, return their id."""

from io import BytesIO
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from PIL import Image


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


def picture(
    width: int = 40, height: int = 20, image_format: str = "PNG", dpi: int | None = None
) -> bytes:
    """A small made-up picture, so no image file has to be in the repository."""
    image: Image.Image = Image.new(mode="RGB", size=(width, height), color=(30, 120, 200))
    buffer = BytesIO()
    if dpi is None:
        image.save(fp=buffer, format=image_format)
    else:
        image.save(fp=buffer, format=image_format, dpi=(dpi, dpi))
    return buffer.getvalue()


def exam_with_scans_started(
    client: TestClient, students: int = 11, variants: bool = False, exercises: int = 1
) -> int:
    """An exam whose scans have started, in a class with `students` active students; its
    form (each variant) has `exercises` exercises."""
    class_id: int = create_class(client)
    for number in range(students):
        add_student(client, class_id, last=f"Muster{number}", first="Kim")
    course_id: int = create_course(client, class_id, create_module(client), term="2026/27")
    exam_id: int = create_exam(client, course_id)
    exam: Any = client.get(url=f"/api/exams/{exam_id}").json()
    for _ in range(exercises):
        create_exercise(client, form_id=exam["forms"][0]["id"])
    if variants:
        assert client.post(url=f"/api/exams/{exam_id}/variants", json={}).status_code == 201
    assert client.post(url=f"/api/exams/{exam_id}/start-scans").status_code == 200
    return exam_id


def upload_scans(
    client: TestClient,
    exam_id: int,
    paths: list[Path],
    kind: str = "stack",
    **fields: object,
) -> Response:
    """Uploads the PDFs (3 pages per copy unless given); the job still has to run."""
    data: dict[str, object] = {"kind": kind, "pages_per_copy": 3} | fields
    return client.post(
        url=f"/api/exams/{exam_id}/uploads",
        data={key: value for key, value in data.items() if value is not None},
        files=[("files", (path.name, path.read_bytes(), "application/pdf")) for path in paths],
    )


def scans_of(client: TestClient, exam_id: int) -> Any:  # noqa: ANN401 -- JSON
    response: Response = client.get(url=f"/api/exams/{exam_id}/scans")
    assert response.status_code == 200
    return response.json()
