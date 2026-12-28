"""The review set of a graded exam (M11 step 1): flagged and blank answers, those a current
consistency warning names, and the random sample drawn with the exam's stored seed."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.test_cohort import Cohort
from tests.integration.test_grading import sheets, start, status_of
from tests.integration.test_pseudonymization import Ready
from trace_app.db.models.exam import Exam
from trace_app.domain.review import ReviewReason
from trace_app.llm.backend import GraderBackend
from trace_app.services import cohort, review

type Json = Any


def review_set(session: Session, exam_id: int) -> dict[int, ReviewReason]:
    """Closes the session afterwards: an open one keeps the database locked for the API."""
    found: dict[int, ReviewReason] = review.review_set_of(session, exam_id)
    session.close()
    return found


def test_the_review_set_of_a_graded_exam(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two answers graded by the AI are enough for a cohort pass (the test exam has 3 copies).
    monkeypatch.setattr(cohort, "MIN_ANSWERS", 2)
    assert review_set(session, exam.id) == {}  # nothing graded yet
    assert start(client, exam.id).status_code == 201
    grade_with(Cohort())
    assert status_of(client, exam.id) == "review"

    # Exercise 1: a blank answer, and the two others named in its warning. Exercise 2: two of
    # three named in its warning; the one left is the sample.
    found: dict[int, ReviewReason] = review_set(session, exam.id)
    assert sorted(found.values()) == ["consistency"] * 4 + ["flag", "sample"]
    blank: int = int(sheets(client, exam.copies[0])[0]["id"])
    assert found[blank] == "flag"
    assert review_set(session, exam.id) == found  # the same every time

    # A note makes that grade and the exercise's warnings out of date. The answer isn't dropped
    # from the exercise's draw meanwhile, and what the other exercise has stays.
    first, _second = exam.exercises
    answers: Json = client.get(url=f"/api/exercises/{first}/results").json()["answers"]
    noted: int = next(int(a["sheet_id"]) for a in answers if a["state"] == "graded")
    note = client.put(url=f"/api/answer-sheets/{noted}/note", json={"note": "x = 5"})
    assert note.status_code == 200
    now: dict[int, ReviewReason] = review_set(session, exam.id)
    of_first: set[int] = {int(a["sheet_id"]) for a in answers}
    assert "consistency" not in {now.get(sheet) for sheet in of_first}
    assert {s for s, r in now.items() if r == "consistency"} == {
        s for s, r in found.items() if r == "consistency"
    } - of_first
    assert sum(r == "sample" for r in now.values()) == 1


def test_every_exam_gets_its_own_seed(exam: Ready, client: TestClient, session: Session) -> None:
    course: int = int(client.get(url=f"/api/exams/{exam.id}").json()["course"]["id"])
    copied = client.post(
        url=f"/api/exams/{exam.id}/copy",
        json={"course_id": course, "title": "Copy", "exam_date": "2027-01-15"},
    )
    assert copied.status_code == 201, copied.json()
    seeds: list[int] = list(session.scalars(select(Exam.review_seed)))
    assert len(set(seeds)) == 2
