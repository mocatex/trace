"""The gradebook of a course (M13 step 5): the marks of released exams, provisional or final, and
the module mark by the exams' weights."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import update
from sqlalchemy.orm import Session

from tests.integration.test_final import finish
from tests.integration.test_pseudonymization import Ready
from tests.integration.test_release import checked, release
from tests.integration.test_reports import reports_of
from tests.integration.test_teacher_notes import graded, work
from tests.integration.test_veto_regrades import compare, grade_again, other_points, points_of
from tests.integration.test_vetoes import REASON, hand_in, veto
from trace_app.db.models.exam import Exam

type Json = Any

__all__: list[str] = ["checked", "graded", "work"]  # fixtures


def course_of(client: TestClient, exam_id: int) -> int:
    return int(client.get(url=f"/api/exams/{exam_id}").json()["course"]["id"])


def gradebook(client: TestClient, exam_id: int) -> Json:
    found: Response = client.get(url=f"/api/courses/{course_of(client, exam_id)}/gradebook")
    assert found.status_code == 200, found.text
    return found.json()


def set_weight(client: TestClient, exam_id: int, weight: float) -> Response:
    return client.put(url=f"/api/exams/{exam_id}/weight", json={"weight": weight})


def test_marks_come_with_the_release(checked: Ready, client: TestClient) -> None:
    before: Json = gradebook(client, checked.id)
    assert [(e["id"], e["state"], e["weight"]) for e in before["exams"]] == [
        (checked.id, "open", 1)
    ]
    assert len(before["rows"]) == 4
    assert all((r["marks"], r["module"], r["missing"]) == ({}, None, 0) for r in before["rows"])

    release(client, checked.id)
    found: Json = gradebook(client, checked.id)
    assert found["exams"][0]["state"] == "provisional"
    marks: Json = {c["student"]["id"]: c["mark"] for c in reports_of(client, checked.id)["copies"]}
    key: str = str(checked.id)
    assert {
        r["student"]["id"]: r["marks"][key] for r in found["rows"] if key in r["marks"]
    } == marks
    for row in found["rows"]:
        if row["marks"]:
            assert row["module"]["average"] == row["marks"][key]
            assert row["module"]["mark"] % 0.5 == 0
            assert row["missing"] == 0
    [absent] = [r for r in found["rows"] if not r["marks"]]
    assert (absent["module"], absent["missing"]) == (None, 1)

    finish(client, checked.id)
    assert gradebook(client, checked.id)["exams"][0]["state"] == "final"


def test_a_contested_mark_changes_once_it_counts(checked: Ready, client: TestClient) -> None:
    release(client, checked.id)
    copy: int = checked.copies[0]
    [item] = hand_in(client, checked.id, veto(client, copy, REASON)).json()["items"]
    before: Json = gradebook(client, checked.id)
    old: Json = points_of(client, checked.id, item)
    grade_again(client, item, other_points(old["points"]))
    assert gradebook(client, checked.id) == before  # not compared yet
    compare(client, checked.id)
    assert gradebook(client, checked.id) != before


def test_an_exam_can_count_more_or_not_at_all(checked: Ready, client: TestClient) -> None:
    release(client, checked.id)
    finish(client, checked.id)  # still possible: the results don't change by it
    found: Json = set_weight(client, checked.id, 2.5).json()
    assert found["exams"][0]["weight"] == 2.5
    assert any(r["module"] for r in found["rows"])

    none: Json = set_weight(client, checked.id, 0).json()
    assert all((r["module"], r["missing"]) == (None, 0) for r in none["rows"])
    assert any(r["marks"] for r in none["rows"])
    for wrong in (-1, 101, 1.234):
        assert set_weight(client, checked.id, wrong).status_code == 422
    assert client.get(url="/api/courses/999/gradebook").status_code == 404


def test_a_student_who_left_stays_without_a_hint(checked: Ready, client: TestClient) -> None:
    release(client, checked.id)
    [absent] = [r for r in gradebook(client, checked.id)["rows"] if not r["marks"]]
    client.post(url="/api/students/leave", json={"ids": [absent["student"]["id"]]})
    [row] = [r for r in gradebook(client, checked.id)["rows"] if not r["marks"]]
    assert (row["left"], row["missing"]) == (True, 0)


def test_evaluation_exams_are_not_in_it(
    checked: Ready, client: TestClient, session: Session
) -> None:
    session.execute(update(Exam).values(is_evaluation=True))
    session.commit()
    session.close()
    assert gradebook(client, checked.id)["exams"] == []


@pytest.mark.parametrize(argnames="weight", argvalues=[Decimal("0.5"), Decimal(3)])
def test_the_weight_is_kept(checked: Ready, client: TestClient, weight: Decimal) -> None:
    set_weight(client, checked.id, float(weight))
    assert gradebook(client, checked.id)["exams"][0]["weight"] == float(weight)
