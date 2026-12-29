"""Student reports while the exam is in the review (M12 step 1): the preview of a copy's report,
always from the results as they are now, and the teacher's message to the class."""

import base64
import io
import re
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tests.integration.test_pseudonymization import Ready
from tests.integration.test_review_decisions import detail, own, scored
from tests.integration.test_teacher_notes import graded, work
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam, Exercise

type Json = Any

__all__: list[str] = ["graded", "work"]  # fixtures


def reports_of(client: TestClient, exam_id: int) -> Json:
    return client.get(url=f"/api/exams/{exam_id}/reports").json()


def report(client: TestClient, copy_id: int) -> str:
    found: Response = client.get(url=f"/api/copies/{copy_id}/report")
    assert found.status_code == 200, found.text
    return found.text


def copy_of(client: TestClient, sheet_id: int) -> int:
    return int(detail(client, sheet_id)["answer"]["copy_id"])


def test_every_copy_has_a_report_with_its_answers(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    copies: Json = reports_of(client, exam.id)["copies"]
    assert [c["copy_id"] for c in copies] == exam.copies
    assert all(c["student"] and c["variant"] is None for c in copies)

    sheet: int = scored(client, graded)
    copy: Json = next(c for c in copies if c["copy_id"] == copy_of(client, sheet))
    html: str = report(client, copy["copy_id"])
    assert f"{copy['student']['first_name']} {copy['student']['last_name']}" in html
    others: set[str] = {c["student"]["last_name"] for c in copies if c is not copy}
    assert not [name for name in others if name in html]
    for criterion in detail(client, sheet)["grade"]["breakdown"]:
        assert criterion["description"] in html
    address: str = r'class="answer" src="data:image/webp;base64,([^"]+)"'
    pictures: list[str] = [m.group(1) for m in re.finditer(address, html)]
    assert len(pictures) >= len(exam.exercises)
    with Image.open(fp=io.BytesIO(base64.b64decode(pictures[0]))) as picture:
        assert picture.width <= 1400


def test_a_report_cannot_reach_trace(exam: Ready, client: TestClient, graded: list[Json]) -> None:
    headers = client.get(url=f"/api/copies/{exam.copies[0]}/report").headers
    assert headers["content-security-policy"].startswith("sandbox allow-scripts")
    assert "allow-same-origin" not in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"


def test_own_points_replace_the_ai_s_in_the_report(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    sheet: int = scored(client, graded)
    copy: int = copy_of(client, sheet)
    read: int = report(client, copy).count("What the AI read") + report(client, copy).count(
        "Was die KI gelesen hat"
    )
    assert own(client, sheet).status_code == 201
    html: str = report(client, copy)
    assert "Not what was asked." in html
    assert "Read the task again." in html
    assert "Same as copy 2" not in html  # only for the teacher
    # Their reading no longer counts, so it isn't shown for this answer.
    assert html.count("What the AI read") + html.count("Was die KI gelesen hat") == read - 1


def test_the_sample_solution_only_if_the_exam_shows_it(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    session.execute(update(Exercise).values(sample_solution="Only for **teachers**"))
    session.commit()
    assert "<strong>teachers</strong>" not in report(client, exam.copies[0])
    found: Exam = session.get_one(entity=Exam, ident=exam.id)
    found.settings = {**found.settings, "show_sample_solution": True}
    session.commit()
    session.close()
    assert "<strong>teachers</strong>" in report(client, exam.copies[0])


def test_the_message_is_in_every_report(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    url: str = f"/api/exams/{exam.id}/report-message"
    saved: Response = client.put(url=url, json={"message": "  Well done!\nSee you Monday. "})
    assert saved.json()["message"] == "Well done!\nSee you Monday."
    assert all("Well done!\nSee you Monday." in report(client, c) for c in exam.copies)
    client.put(url=url, json={"message": "Well done!\nSee you Monday."})  # no change, no event
    assert client.put(url=url, json={"message": "x" * 2001}).status_code == 422
    actions: list[str] = list(session.scalars(select(AuditEvent.action)))
    assert actions.count("report_message_changed") == 1


def test_reports_only_in_the_review(
    exam: Ready, client: TestClient, work: Callable[..., None]
) -> None:
    """Before it, there are no results to report."""
    refused: Response = client.get(url=f"/api/copies/{exam.copies[0]}/report")
    assert (refused.status_code, refused.json()["code"]) == (409, "exam_not_in_review")
    refused = client.put(url=f"/api/exams/{exam.id}/report-message", json={"message": "Hi"})
    assert (refused.status_code, refused.json()["code"]) == (409, "exam_not_in_review")
    assert client.get(url="/api/copies/9999/report").status_code == 404
