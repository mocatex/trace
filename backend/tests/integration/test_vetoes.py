"""Contested exercises (M13 step 1): the file a report's own form makes is read again, belongs to
the student by its token, and only ever adds. Late files wait for the teacher."""

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.helpers import create_exam
from tests.integration.test_pseudonymization import Ready
from tests.integration.test_release import checked, release, send
from tests.integration.test_reports import report, reports_of
from tests.integration.test_teacher_notes import graded, work
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.report import Report
from trace_app.db.models.review import HumanGrade
from trace_app.db.models.scan import Submission

type Json = Any

__all__: list[str] = ["checked", "graded", "work"]  # fixtures

FIXTURE: Path = Path(__file__).parents[1] / "fixtures" / "reports" / "veto.json"
DEADLINE = "2027-01-15"
IN_TIME = "2027-01-15T23:59:00+01:00"
REASON = "My loop starts at 0, see line 2."


@pytest.fixture
def released(checked: Ready, client: TestClient) -> Ready:
    assert release(client, checked.id, DEADLINE).status_code == 200
    return checked


def form_of(client: TestClient, copy_id: int) -> Json:
    """What the form in the copy's report knows (reports/templates/report.js reads the same)."""
    found = re.search(
        r'id="contest-form">(.*?)</script>', string=report(client, copy_id), flags=re.DOTALL
    )
    assert found is not None
    return json.loads(found.group(1))


def veto(
    client: TestClient, copy_id: int, *reasons: str | None, at: str = IN_TIME, **changes: Json
) -> str:
    """The file the copy's form makes: a reason per exercise, None for one not contested. Its
    shape is that of the fixture, which the form really makes (reportsForm.test.ts)."""
    form: Json = form_of(client, copy_id)
    file: Json = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert file.keys() == {"format", "version", "exam_code", "report_token", "created_at", "items"}
    file |= {key: form[key] for key in ("format", "version", "exam_code", "report_token")}
    file["created_at"] = at
    file["items"] = [
        dict(zip(file["items"][0], (exercise["id"], exercise["label"], reason), strict=True))
        for exercise, reason in zip(form["exercises"], reasons, strict=False)
        if reason is not None
    ]
    return json.dumps(file | changes)


def hand_in(client: TestClient, exam_id: int, *texts: str, accept_late: bool = False) -> Response:
    files: Json = [
        {"name": f"veto_{n}.json", "text": text, "accept_late": accept_late}
        for n, text in enumerate(texts, start=1)
    ]
    return client.post(url=f"/api/exams/{exam_id}/vetoes", json={"files": files})


def results(response: Response) -> list[tuple[str, int, int]]:
    assert response.status_code == 200, response.text
    return [(r["outcome"], r["added"], r["changed"]) for r in response.json()["results"]]


def items(client: TestClient, exam_id: int) -> list[Json]:
    return client.get(url=f"/api/exams/{exam_id}/vetoes").json()["items"]


def reasons(client: TestClient, exam_id: int) -> list[tuple[int, int, str]]:
    return [(i["copy_id"], i["exercise_id"], i["reason"]) for i in items(client, exam_id)]


def test_files_made_by_the_reports_are_matched_by_their_token(
    released: Ready, client: TestClient, session: Session
) -> None:
    one, two, _ = released.copies
    first, second = released.exercises
    found: Response = hand_in(
        client,
        released.id,
        veto(client, two, None, REASON),
        "\ufeff " + veto(client, one, REASON, "Die Klasse «Übung» ist richtig.") + "\n",
    )
    assert results(found) == [("imported", 1, 0), ("imported", 2, 0)]
    names: dict[int, Json] = {
        c["copy_id"]: c["student"] for c in reports_of(client, released.id)["copies"]
    }
    assert [r["student"] for r in found.json()["results"]] == [names[two], names[one]]
    assert sorted(reasons(client, released.id)) == [
        (one, first, REASON),
        (one, second, "Die Klasse «Übung» ist richtig."),
        (two, second, REASON),
    ]
    assert found.json()["items"] == items(client, released.id)
    assert all(not i["late"] and not i["regraded"] for i in items(client, released.id))
    assert not {"points", "mark", "grade"} & items(client, released.id)[0].keys()
    events = session.scalars(select(AuditEvent).where(AuditEvent.entity_type == "veto_item"))
    assert [e.action for e in events] == ["contested"] * 3


def test_a_second_file_only_adds(released: Ready, client: TestClient) -> None:
    copy: int = released.copies[0]
    first, second = released.exercises
    old: str = veto(client, copy, REASON, at="2027-01-10T10:00:00+01:00")
    new: str = veto(client, copy, "Line 2 is right after all", REASON, at=IN_TIME)
    assert results(hand_in(client, released.id, old)) == [("imported", 1, 0)]
    assert results(hand_in(client, released.id, old)) == [("nothing_new", 0, 0)]
    assert results(hand_in(client, released.id, new)) == [("imported", 1, 1)]
    after: list[Json] = [(copy, first, "Line 2 is right after all"), (copy, second, REASON)]
    assert reasons(client, released.id) == after
    # The older file again: the newer reason stays.
    assert results(hand_in(client, released.id, old)) == [("nothing_new", 0, 0)]
    assert reasons(client, released.id) == after


def test_the_order_of_the_files_does_not_matter(released: Ready, client: TestClient) -> None:
    copy: int = released.copies[0]
    old: str = veto(client, copy, "The first reason", REASON, at="2027-01-10T10:00:00+01:00")
    new: str = veto(client, copy, "The second reason", at=IN_TIME)
    assert results(hand_in(client, released.id, new, old)) == [
        ("imported", 1, 0),
        ("imported", 1, 0),
    ]
    assert [r for *_, r in reasons(client, released.id)] == ["The second reason", REASON]


def test_a_late_file_waits_for_the_teacher(released: Ready, client: TestClient) -> None:
    copy: int = released.copies[0]
    # 00:01 the day after, where the student is; in UTC it's still the last day.
    late: str = veto(client, copy, REASON, at="2027-01-16T00:01:00+01:00")
    found: Response = hand_in(client, released.id, late)
    assert results(found) == [("late", 1, 0)]
    result: Json = found.json()["results"][0]
    assert (result["filed_on"], result["deadline"]) == ("2027-01-16", DEADLINE)
    assert items(client, released.id) == []
    assert results(hand_in(client, released.id, late, accept_late=True)) == [("imported", 1, 0)]
    assert [i["late"] for i in items(client, released.id)] == [True]
    assert results(hand_in(client, released.id, late)) == [("nothing_new", 0, 0)]


def test_without_a_deadline_nothing_is_late(checked: Ready, client: TestClient) -> None:
    release(client, checked.id)
    text: str = veto(client, checked.copies[0], REASON, at="2031-01-01T00:00:00+01:00")
    assert results(hand_in(client, checked.id, text)) == [("imported", 1, 0)]


def test_a_file_that_cannot_be_used_does_not_hold_up_the_others(
    released: Ready, client: TestClient
) -> None:
    copy: int = released.copies[0]
    good: str = veto(client, copy, REASON)
    strange: Json = json.loads(good)
    strange["items"][0]["exercise_id"] = "999999"
    found: Response = hand_in(
        client,
        released.id,
        "Hello",
        veto(client, copy, REASON, version=2),
        veto(client, copy, "-"),
        json.dumps(strange),
        veto(client, copy, REASON, report_token="preview"),
        veto(client, copy, REASON, report_token="0123456789"),
        good,
    )
    assert [outcome for outcome, *_ in results(found)] == [
        *["unreadable"] * 4,
        "preview",
        "unknown_report",
        "imported",
    ]
    assert len(items(client, released.id)) == 1


def test_a_file_of_another_exam_says_which(
    released: Ready, client: TestClient, session: Session
) -> None:
    details: Json = client.get(url=f"/api/exams/{released.id}").json()
    other: Exam | None = session.get(
        entity=Exam, ident=create_exam(client, int(details["course"]["id"]), code="OTHER-01")
    )
    assert other is not None
    theirs = Submission(exam_id=other.id)
    session.add(theirs)
    session.add(Report(submission=theirs, kind="provisional", token="other", file_name="x.html"))
    session.commit()
    session.close()

    text: str = veto(client, released.copies[0], REASON, report_token="other")
    found: Response = hand_in(client, released.id, text)
    assert results(found) == [("other_exam", 0, 0)]
    assert found.json()["results"][0]["exam_code"] == "OTHER-01"


def test_what_is_graded_again_stays(released: Ready, client: TestClient, session: Session) -> None:
    copy: int = released.copies[0]
    first, second = released.exercises
    hand_in(client, released.id, veto(client, copy, REASON, at="2027-01-10T10:00:00+01:00"))
    item: int = int(items(client, released.id)[0]["id"])
    grade: AIGrade | None = session.scalar(
        select(AIGrade)
        .join(AnswerSheet)
        .where(AnswerSheet.submission_id == copy, AnswerSheet.exercise_id == first)
    )
    assert grade is not None
    session.add(
        HumanGrade(
            answer_sheet_id=grade.answer_sheet_id,
            ai_grade_id=grade.id,
            rubric_version_id=grade.rubric_version_id,
            kind="veto_regrade",
            points=grade.points or Decimal(0),
            breakdown=[],
            reason=None,
        )
    )
    session.commit()
    session.close()

    newer: str = veto(client, copy, "Another reason later", REASON)
    assert results(hand_in(client, released.id, newer)) == [("imported", 1, 0)]
    assert [(i["exercise_id"], i["reason"], i["regraded"]) for i in items(client, released.id)] == [
        (first, REASON, True),
        (second, REASON, False),
    ]
    refused: Response = client.delete(url=f"/api/vetoes/{item}")
    assert (refused.status_code, refused.json()["code"]) == (409, "veto_regraded")


def test_an_exercise_can_be_taken_off_the_list(released: Ready, client: TestClient) -> None:
    text: str = veto(client, released.copies[0], REASON, REASON)
    first, second = hand_in(client, released.id, text).json()["items"]
    left: Json = client.delete(url=f"/api/vetoes/{first['id']}").json()["items"]
    assert left == [second]
    assert client.delete(url=f"/api/vetoes/{first['id']}").status_code == 404


def test_contested_reports_cannot_be_taken_back(released: Ready, client: TestClient) -> None:
    """Also if the teacher forgot to tick them off: the student has their report."""
    text: str = veto(client, released.copies[0], REASON)
    item: Json = hand_in(client, released.id, text).json()["items"][0]
    url: str = f"/api/exams/{released.id}/release"
    refused: Response = client.delete(url=url)
    assert (refused.status_code, refused.json()["code"]) == (409, "copies_contested")
    client.delete(url=f"/api/vetoes/{item['id']}")
    assert client.delete(url=url).status_code == 200
    # Its reports are gone, and with them their tokens; before the release nothing comes in.
    assert hand_in(client, released.id, text).json()["code"] == "exam_not_released"
    release(client, released.id, DEADLINE)
    assert results(hand_in(client, released.id, text)) == [("unknown_report", 0, 0)]


def test_students_can_contest_while_a_late_exam_is_on_its_way(
    released: Ready, client: TestClient
) -> None:
    assert send(client, released.copies[0]).status_code == 200
    back: Response = client.post(url=f"/api/exams/{released.id}/back-to-scans")
    assert back.status_code == 200, back.text
    exam: Json = client.get(url=f"/api/exams/{released.id}").json()
    assert (exam["status"], exam["released"]) == ("ingest", True)
    assert exam["progress"]["reports_to_send"] == 2
    text: str = veto(client, released.copies[0], REASON)
    assert results(hand_in(client, released.id, text)) == [("imported", 1, 0)]
