"""Grading contested answers again (M13 step 2): without the old points until all are done, then
both side by side. From then on the new points count, but never in the first reports."""

import re
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

from tests.integration.test_pseudonymization import Ready
from tests.integration.test_release import checked, files, set_deadline
from tests.integration.test_reports import reports_of
from tests.integration.test_review_decisions import overview
from tests.integration.test_teacher_notes import graded, work
from tests.integration.test_vetoes import (
    IN_TIME,
    REASON,
    hand_in,
    items,
    released,
    results,
    veto,
)
from trace_app.storage.data_dir import DataDir

type Json = Any

__all__: list[str] = ["checked", "graded", "released", "work"]  # fixtures

REPLY = "Line 2 is right after all."


def grade_again(client: TestClient, item: Json, points: float, reply: str = REPLY) -> Response:
    """All points on the first criteria, as many as fit."""
    left: float = points
    breakdown: Json = {}
    for criterion in client.get(url=f"/api/vetoes/{item['id']}").json()["criteria"]:
        given: float = min(left, criterion["max_points"])
        breakdown[criterion["id"]] = {"points": given, "comment": f"{given} given"}
        left -= given
    url: str = f"/api/vetoes/{item['id']}/grade"
    return client.post(url=url, json={"breakdown": breakdown, "feedback": reply})


def compare(client: TestClient, exam_id: int) -> Response:
    return client.post(url=f"/api/exams/{exam_id}/vetoes/compare")


def points_of(client: TestClient, exam_id: int, item: Json) -> Json:
    """As the results table shows the answer."""
    return next(
        a
        for exercise in overview(client, exam_id)["exercises"]
        for a in exercise["answers"]
        if a["copy_id"] == item["copy_id"] and exercise["exercise_id"] == item["exercise_id"]
    )


def other_points(old: float) -> float:
    return 0 if old > 0 else 1


def test_the_old_points_show_only_once_all_are_graded_again(
    released: Ready, client: TestClient
) -> None:
    text: str = veto(client, released.copies[0], REASON, REASON)
    one, two = hand_in(client, released.id, text).json()["items"]
    old: Json = points_of(client, released.id, one)
    new: float = other_points(old["points"])
    shown: Json = client.get(url=f"/api/vetoes/{one['id']}").json()
    assert shown["reason"] == REASON
    assert shown["given"] is None
    assert shown["parts"][0]["picture_url"]
    assert not {"grade", "points", "transcription", "student"} & shown.keys()

    found: Response = grade_again(client, one, new)
    assert found.status_code == 201, found.text
    assert [(i["state"], i["points"]) for i in found.json()["items"]] == [
        ("regraded", None),
        ("open", None),
    ]
    assert found.json()["marks"] == []
    assert points_of(client, released.id, one) == old  # nowhere yet
    refused: Response = compare(client, released.id)
    assert (refused.status_code, refused.json()["code"]) == (409, "vetoes_open")
    assert refused.json()["ids"] == [two["id"]]

    # A typo can still be corrected.
    assert grade_again(client, one, 4).status_code == 201
    assert grade_again(client, one, new, reply=" Corrected. ").status_code == 201
    given: Json = client.get(url=f"/api/vetoes/{one['id']}").json()["given"]
    assert given["feedback"] == "Corrected."
    assert sum(c["points"] for c in given["breakdown"]) == new

    same = float(points_of(client, released.id, two)["points"])
    grade_again(client, two, same)
    after: Json = compare(client, released.id).json()
    assert [i["points"] for i in after["items"]] == [
        {"before": old["points"], "after": new},
        {"before": same, "after": same},
    ]
    [mark] = after["marks"]
    assert (mark["mark"]["after"] > mark["mark"]["before"]) == (new > old["points"])
    late: Response = grade_again(client, one, 4)
    assert (late.status_code, late.json()["code"]) == (409, "veto_compared")


def test_new_points_count_but_not_in_the_first_report(
    released: Ready, client: TestClient, data_dir: DataDir
) -> None:
    copy: int = released.copies[0]
    text: str = veto(client, copy, REASON)
    [item] = hand_in(client, released.id, text).json()["items"]
    before: Json = reports_of(client, released.id)
    old: Json = points_of(client, released.id, item)
    path: Path = next(f for f in files(data_dir) if f.name == _file(before, copy))
    report: str = path.read_text(encoding="utf-8")
    grade_again(client, item, other_points(old["points"]))
    compare(client, released.id)

    now: Json = points_of(client, released.id, item)
    assert (now["points"], now["own"], now["vetoed"]) == (
        other_points(old["points"]),
        True,
        True,
    )
    detail: Json = client.get(url=f"/api/answer-sheets/{now['sheet_id']}/result").json()
    assert detail["own_grade"]["feedback"] == REPLY

    # The student's file is made again: it says what it said.
    assert reports_of(client, released.id) == before
    path.unlink()
    assert client.get(url=f"/api/copies/{copy}/report").status_code == 200
    assert path.read_text(encoding="utf-8") == report
    set_deadline(client, released.id, "2027-02-01")
    assert REPLY not in path.read_text(encoding="utf-8")


def _file(reports: Json, copy_id: int) -> str:
    return str(next(c["report"]["file_name"] for c in reports["copies"] if c["copy_id"] == copy_id))


def test_graded_again_once_is_enough(released: Ready, client: TestClient) -> None:
    copy: int = released.copies[0]
    first, second = released.exercises
    hand_in(client, released.id, veto(client, copy, REASON, at="2027-01-10T10:00:00+01:00"))
    [item] = items(client, released.id)
    grade_again(client, item, 1)
    refused: Response = client.delete(url=f"/api/vetoes/{item['id']}")
    assert (refused.status_code, refused.json()["code"]) == (409, "veto_regraded")
    compare(client, released.id)

    # Another file later: what is done stays and stays visible, the new exercise is open.
    newer: str = veto(client, copy, "Another reason later", REASON, at=IN_TIME)
    found: Response = hand_in(client, released.id, newer)
    assert results(found) == [("imported", 1, 0)]
    assert [(i["exercise_id"], i["reason"], i["state"]) for i in found.json()["items"]] == [
        (first, REASON, "compared"),
        (second, REASON, "open"),
    ]
    assert found.json()["marks"] == []


def test_points_have_to_fit_and_the_student_gets_an_answer(
    released: Ready, client: TestClient
) -> None:
    [item] = hand_in(client, released.id, veto(client, released.copies[0], REASON)).json()["items"]
    assert grade_again(client, item, 1, reply="  ").status_code == 422
    refused: Response = client.post(
        url=f"/api/vetoes/{item['id']}/grade", json={"breakdown": {}, "feedback": REPLY}
    )
    assert (refused.status_code, refused.json()["code"]) == (409, "points_invalid")
    assert items(client, released.id)[0]["state"] == "open"


def test_the_report_asks_for_reasons_that_stand_alone(released: Ready, client: TestClient) -> None:
    html: str = client.get(url=f"/api/copies/{released.copies[0]}/report").text
    assert re.search(r"nicht «wie oben»|not &#34;same as above&#34;", string=html)
