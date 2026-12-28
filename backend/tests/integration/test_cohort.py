"""The cohort pass (M10 step 1): after pass 1, one AI call per exercise sees every graded answer
by pseudonym and returns observations and consistency warnings; it never changes points. It
runs only once every answer is graded, only names pseudonyms it was sent (else asked again, then
stored as failed), is skipped for too few answers or with the setting off, pauses the run at the
usage limit, and is redone by the next run once the grades it saw change. The Grading step's
results show it."""

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any, Literal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.helpers import answer, name_box, save_regions
from tests.integration.test_grading import calls, progress, start, status_of
from tests.integration.test_pseudonymization import Ready
from trace_app.db.base import utc_now
from trace_app.db.models.cohort import CohortPass
from trace_app.db.models.grading import AIGrade
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GradeRequest,
    GraderError,
    UsageLimitError,
)
from trace_app.llm.fake import FakeBackend, FakeSettings
from trace_app.services import cohort

type Json = Any
type Reply = Literal["ok", "stranger", "error", "limit"]


class Cohort:
    """Grades every answer like the fake grader (always a valid result) and answers each cohort
    request as `script` says: findings naming the pseudonyms it was sent, a warning naming a
    pseudonym it wasn't sent, a failed call, or the usage limit. Keeps the order of the calls."""

    name: str = "fake"

    def __init__(self, script: Callable[[AiRequest], Reply] = lambda _request: "ok") -> None:
        self.script: Callable[[AiRequest], Reply] = script
        self.order: list[str] = []
        self.requests: list[AiRequest] = []

    def grade(self, request: GradeRequest) -> GradeReply:
        self.order.append("grade")
        return FakeBackend(lambda: FakeSettings(invalid_percent=0, flag_percent=0)).grade(request)

    def ask(self, request: AiRequest) -> GradeReply:
        assert request.purpose == "cohort"
        self.order.append("cohort")
        self.requests.append(request)
        sent: list[str] = pseudonyms_sent(request)
        named: list[str] = sent[:2]
        match self.script(request):
            case "error":
                raise GraderError("The call timed out")
            case "limit":
                raise UsageLimitError(resume_after=utc_now() + timedelta(hours=1))
            case "stranger":
                named = [sent[0], "ZZZZ-ZZZZ"]
            case "ok":
                pass
        output: Json = {
            "observations": [
                {
                    "type": "rubric_gap",
                    "description": "Criterion 1 is read two ways.",
                    "pseudonyms": [sent[0]],
                }
            ],
            "consistency_warnings": [
                {"description": "Same mistake, different points.", "pseudonyms": named}
            ],
        }
        return GradeReply(output=output, raw=json.dumps(output), model="fake")


def pseudonyms_sent(request: AiRequest) -> list[str]:
    material: Json = request.material
    return [str(answer["pseudonym"]) for answer in material["answers"]]


@pytest.fixture
def few(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two answers graded by the AI are enough (the test exam has 3 copies)."""
    monkeypatch.setattr(cohort, "MIN_ANSWERS", 2)


def passes(session: Session) -> list[CohortPass]:
    found: list[CohortPass] = list(session.scalars(select(CohortPass).order_by(CohortPass.id)))
    for one in found:
        _ = list(one.observations)  # loaded before the session closes
    session.close()
    return found


def results(client: TestClient, exam_id: int) -> Json:
    return client.get(url=f"/api/exams/{exam_id}/grading/results").json()


def answers_of(client: TestClient, exercise_id: int) -> Json:
    return client.get(url=f"/api/exercises/{exercise_id}/results").json()


def test_after_pass_1_each_exercise_gets_a_cohort_pass_and_the_exam_moves_on(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
    few: None,
) -> None:
    grader = Cohort()
    assert start(client, exam.id).status_code == 201
    assert progress(client, exam.id)["cohort"] == {
        "on": True,
        "to_do": 0,
        "waiting": 2,
        "done": 0,
        "failed": 0,
        "too_few": 0,
    }
    grade_with(grader)

    # Every answer first (5 calls: one answer is blank), then one cohort call per exercise.
    assert grader.order == ["grade"] * 5 + ["cohort"] * 2
    assert status_of(client, exam.id) == "review"
    assert progress(client, exam.id)["cohort"]["done"] == 2
    found: list[CohortPass] = passes(session)
    assert [p.outcome for p in found] == ["done", "done"]
    assert [[o.type for o in p.observations] for p in found] == [["rubric_gap", "consistency"]] * 2

    # Only the answers graded by the AI go in, as text, by pseudonym; never a name or picture.
    first, second = exam.exercises
    one: Json = answers_of(client, first)
    graded: list[str] = [a["pseudonym"] for a in one["answers"] if a["state"] == "graded"]
    # The two exercises' passes run side by side: find exercise 1's by its heading.
    heading: str = f"# Exercise {one['label']}\n"
    [request] = [
        r for r in grader.requests if heading in json.dumps(r.record()).replace("\\n", "\n")
    ]
    assert pseudonyms_sent(request) == graded
    text: str = json.dumps(request.record())
    assert all(p in text for p in graded)
    assert '"type": "image"' not in text.split('"blocks"')[1].split("# The graded answers")[1]
    names: list[Json] = client.get(url=f"/api/exams/{exam.id}/matching").json()["students"]
    assert not any(s["last_name"] in text for s in names)
    cohort_calls = [c for c in calls(session) if c.purpose == "cohort"]
    [call] = [c for c in cohort_calls if c.exercise_id == first]
    assert (call.status, call.pseudonyms) == ("ok", graded)

    # The Grading step: a count per exercise, the observations, the warned answers marked.
    assert [(r["cohort"], r["observations"]) for r in results(client, exam.id)] == [
        ("done", 2),
        ("done", 2),
    ]
    assert [o["type"] for o in one["observations"]] == ["rubric_gap", "consistency"]
    warning: Json = one["observations"][1]["id"]
    assert [a["warnings"] for a in one["answers"] if a["pseudonym"] in graded[:2]] == [
        [warning],
        [warning],
    ]
    detail: Json = client.get(url=f"/api/answer-sheets/{one['answers'][-1]['sheet_id']}/result")
    assert [w["id"] for w in detail.json()["warnings"]] in ([warning], [])
    assert answers_of(client, second)["cohort"] == "done"


def test_pseudonyms_it_was_not_sent_are_asked_for_again_then_the_pass_fails(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
    few: None,
) -> None:
    # Exercise 1: wrong both times. Exercise 2: wrong, then right.
    first, _second = exam.exercises
    tries: dict[int, int] = {}

    def script(request: AiRequest) -> Reply:
        key: int = 1 if "Exercise 1" in json.dumps(request.record()) else 2
        tries[key] = tries.get(key, 0) + 1
        return "stranger" if key == 1 or tries[key] == 1 else "ok"

    grader = Cohort(script)
    assert start(client, exam.id).status_code == 201
    grade_with(grader)
    cohort_calls = [c for c in calls(session) if c.purpose == "cohort"]
    assert sorted(c.status for c in cohort_calls) == ["invalid", "invalid", "invalid", "ok"]
    assert "ZZZZ-ZZZZ" in (cohort_calls[0].error or "")
    assert grader.requests[-1].attempt == 2
    assert "rejected" in json.dumps(grader.requests[-1].record())
    assert sorted(p.outcome for p in passes(session)) == ["done", "failed"]
    assert progress(client, exam.id)["cohort"] | {"on": True} == {
        "on": True,
        "to_do": 0,
        "waiting": 0,
        "done": 1,
        "failed": 1,
        "too_few": 0,
    }
    failed: Json = answers_of(client, first)
    assert (failed["cohort"], failed["observations"]) == ("failed", [])
    assert status_of(client, exam.id) == "review"  # a failed pass isn't redone by itself


def test_too_few_answers_or_the_setting_off_means_no_cohort_pass(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], session: Session
) -> None:
    # Fewer than 5 answers per exercise (the real minimum): no call, and the exam moves on.
    grader = Cohort()
    assert start(client, exam.id).status_code == 201
    assert progress(client, exam.id)["cohort"]["too_few"] == 2
    grade_with(grader)
    assert "cohort" not in grader.order
    assert status_of(client, exam.id) == "review"
    assert [r["cohort"] for r in results(client, exam.id)] == ["too_few", "too_few"]
    assert passes(session) == []


def test_with_the_setting_off_there_is_no_cohort_pass(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
    few: None,
) -> None:
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    found: Json = client.get(url=f"/api/exams/{exam.id}").json()
    fields = ("title", "exam_date", "language", "exam_code", "grade_scale", "is_evaluation")
    body: Json = {k: found[k] for k in fields} | {
        "settings": found["settings"] | {"cohort_pass": False}
    }
    assert client.put(url=f"/api/exams/{exam.id}", json=body).status_code == 200
    assert exam.confirm().status_code == 200
    grader = Cohort()
    assert start(client, exam.id).status_code == 201
    grade_with(grader)
    assert "cohort" not in grader.order
    assert progress(client, exam.id)["cohort"]["on"] is False
    assert status_of(client, exam.id) == "review"
    assert passes(session) == []


def test_the_usage_limit_in_the_cohort_pass_pauses_the_run(
    exam: Ready, client: TestClient, grade_with: Callable[[GraderBackend], None], few: None
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(Cohort(lambda _request: "limit"))
    found: Json = progress(client, exam.id)
    assert (found["run"]["status"], found["run"]["pause_reason"]) == ("paused", "usage_limit")
    assert (found["open"], found["cohort"]["to_do"]) == (0, 2)  # answers done, passes not
    assert status_of(client, exam.id) == "grading"


def test_a_failed_cohort_call_is_tried_once_more(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
    few: None,
) -> None:
    grader = Cohort(lambda request: "error" if request.attempt == 1 else "ok")
    assert start(client, exam.id).status_code == 201
    grade_with(grader)
    cohort_calls = [c for c in calls(session) if c.purpose == "cohort"]
    assert sorted(c.status for c in cohort_calls) == ["error", "error", "ok", "ok"]
    assert [p.outcome for p in passes(session)] == ["done", "done"]


def test_new_grades_make_the_pass_out_of_date_and_the_next_run_redoes_it(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
    few: None,
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(Cohort())
    first, second = exam.exercises
    before: list[int] = [o["id"] for o in answers_of(client, first)["observations"]]

    # Exercise 1's region moves: its answers are graded again, its old pass is out of date.
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    save_regions(
        client, exam.form, [answer(first, page=1, y=0.32), answer(second, page=2), name_box()]
    )
    assert exam.confirm().status_code == 200
    stale: Json = answers_of(client, first)
    assert stale["cohort"] == "waiting"
    assert [o["id"] for o in stale["observations"]] == before  # shown, out of date
    assert all(a["warnings"] == [] for a in stale["answers"])  # not current: no warnings
    assert progress(client, exam.id)["cohort"] | {"on": True} == {
        "on": True,
        "to_do": 0,
        "waiting": 1,
        "done": 1,
        "failed": 0,
        "too_few": 0,
    }

    grader = Cohort()
    assert start(client, exam.id).status_code == 201
    grade_with(grader)
    assert grader.order == ["grade"] * 2 + ["cohort"]  # only exercise 1's pass again
    found: list[CohortPass] = passes(session)
    # The first run's two passes ran side by side, in either order; the redo comes last.
    assert sorted(p.exercise_id for p in found[:2]) == sorted([first, second])
    assert found[2].exercise_id == first
    latest_grades: set[int] = {
        g.id for g in session.scalars(select(AIGrade)) if g.answer_sheet.exercise_id == first
    }
    session.close()
    assert set(found[2].grade_ids) <= latest_grades
    assert answers_of(client, first)["cohort"] == "done"
    assert status_of(client, exam.id) == "review"


def test_in_the_review_a_run_redoes_what_went_out_of_date(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    few: None,
) -> None:
    assert start(client, exam.id).status_code == 201
    grade_with(Cohort())
    assert status_of(client, exam.id) == "review"
    graded: Json = next(
        a for a in answers_of(client, exam.exercises[0])["answers"] if a["state"] == "graded"
    )
    note = client.put(url=f"/api/answer-sheets/{graded['sheet_id']}/note", json={"note": "x = 5"})
    assert note.status_code == 200
    now: Json = progress(client, exam.id)
    assert (now["stale"], now["cohort"]["waiting"], now["cohort"]["done"]) == (1, 1, 1)

    grader = Cohort()
    assert start(client, exam.id).status_code == 201
    grade_with(grader)
    assert grader.order == ["grade", "cohort"]  # only that answer and its exercise's pass
    after: Json = progress(client, exam.id)
    assert (after["stale"], after["cohort"]["done"]) == (0, 2)
    assert status_of(client, exam.id) == "review"
