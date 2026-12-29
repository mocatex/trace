"""What the teacher does about an AI observation in the review (M11 step 3c): having the exercise
graded again with a comment (for everyone it extends the rubric, for some answers it's their
note), or giving full points directly as own points. Nobody loses points that way, own points
always stay, and an answer that still needs a look stays open."""

from collections.abc import Callable
from typing import Any, override

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.test_calibration import full_points, grade_example, suggest, switch_on
from tests.integration.test_cohort import Cohort, few
from tests.integration.test_grading import start
from tests.integration.test_pseudonymization import Ready
from tests.integration.test_review_decisions import approve, item, overview, own
from tests.integration.test_teacher_notes import Recorder, detail, graded, save, work
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import RubricVersion
from trace_app.llm.backend import GraderBackend, GradeReply, GradeRequest, TextBlock
from trace_app.services import calibration

type Json = Any
type Work = Callable[[GraderBackend], None]

__all__: list[str] = ["few", "graded", "work"]  # fixtures

RULE: str = "Any kind of loop counts."


class RecordingCohort(Cohort):
    """Keeps every grading request too."""

    def __init__(self) -> None:
        super().__init__()
        self.graded: list[GradeRequest] = []

    @override
    def grade(self, request: GradeRequest) -> GradeReply:
        self.graded.append(request)
        return super().grade(request)


def regrade(client: TestClient, exercise_id: int, comment: str = RULE, **more: Json) -> Response:
    return client.post(
        url=f"/api/exercises/{exercise_id}/regrade", json={"comment": comment} | more
    )


def give(client: TestClient, exercise_id: int, criteria: list[str], **more: Json) -> Response:
    return client.post(
        url=f"/api/exercises/{exercise_id}/full-points", json={"criteria": criteria} | more
    )


def comparison(client: TestClient, exercise_id: int) -> Json:
    return client.get(url=f"/api/exercises/{exercise_id}/comparison").json()


def exercise_text(request: GradeRequest) -> str:
    return "".join(b.text for b in request.exercise if isinstance(b, TextBlock))


def of_exercise(client: TestClient, answers: list[Json], exercise_id: int) -> list[int]:
    return [
        int(a["sheet_id"])
        for a in answers
        if detail(client, a["sheet_id"])["exercise_id"] == exercise_id
    ]


def grade_id(client: TestClient, sheet_id: int) -> int:
    return int(detail(client, sheet_id)["grade"]["id"])


def criteria_of(client: TestClient, exercise_id: int) -> list[str]:
    return [c["id"] for c in comparison(client, exercise_id)["criteria"]]


# ---- Comparing ---------------------------------------------------------------------------------


def test_the_comparison_shows_each_answer_and_the_class_by_criterion(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    exercise: int = exam.exercises[0]
    found: Json = comparison(client, exercise)
    written: list[int] = of_exercise(client, graded, exercise)
    assert found["scored"] == found["to_ai"] == len(written)  # the blank answer isn't counted
    assert len(found["answers"]) == 3
    assert (found["clarification"], found["compares"]) == ("", False)  # too few to compare
    for number, criterion in enumerate(found["criteria"]):
        points: list[float] = [
            detail(client, sheet)["grade"]["breakdown"][number]["points"] for sheet in written
        ]
        assert criterion["mean"] == round(sum(points) / len(points), 2)
        assert criterion["full"] == sum(p == criterion["max_points"] for p in points)

    sheet: int = written[0]
    assert own(client, sheet, breakdown=zero(client, sheet)).status_code == 201
    [mine] = [a for a in comparison(client, exercise)["answers"] if a["sheet_id"] == sheet]
    assert {c["points"] for c in mine["breakdown"]} == {0}  # own points count here too


def zero(client: TestClient, sheet_id: int) -> Json:
    criteria: Json = detail(client, sheet_id)["criteria"]
    return {c["id"]: {"points": 0, "comment": "No."} for c in criteria}


# ---- Grading again with a comment ------------------------------------------------------------


def test_a_comment_for_everyone_extends_the_rubric_and_grades_the_exercise_again(
    exam: Ready,
    client: TestClient,
    few: None,
    graded: list[Json],
    work: Work,
    session: Session,
) -> None:
    exercise, other = exam.exercises[:2]
    written: list[int] = of_exercise(client, graded, exercise)
    before: dict[int, int] = {a["sheet_id"]: grade_id(client, a["sheet_id"]) for a in graded}
    kept, approved = written[0], written[1]
    assert own(client, kept, breakdown=zero(client, kept)).status_code == 201
    assert approve(client, exam.id, before[approved]).status_code == 200

    sent: Json = regrade(client, exercise, f"  {RULE} ").json()
    [waiting] = sent["regrades"]
    assert (waiting["exercise_id"], waiting["job"]["status"]) == (exercise, "queued")
    assert comparison(client, exercise)["clarification"] == RULE
    again: Response = regrade(client, exercise, "Another rule.")
    assert (again.status_code, again.json()["code"]) == (409, "exercise_regrade_running")

    grader = RecordingCohort()
    work(grader)
    assert len(grader.graded) == len(written)  # only this exercise, without its blank answer
    assert all(RULE in exercise_text(request) for request in grader.graded)
    assert grader.order.count("cohort") == 1

    after: Json = overview(client, exam.id)
    assert after["regrades"] == []
    assert client.get(url=f"/api/exams/{exam.id}").json()["status"] == "review"
    states: dict[int, str] = {e["exercise_id"]: e["cohort"] for e in after["exercises"]}
    assert states[exercise] == states[other] == "done"
    for answer in graded:
        sheet = int(answer["sheet_id"])
        assert (grade_id(client, sheet) != before[sheet]) == (sheet in written)
    assert detail(client, kept)["answer"]["points"] == 0  # own points stay
    reopened: Json | None = item(client, exam.id, approved)
    assert reopened is None or reopened["state"] == "open"

    versions = session.scalars(
        select(RubricVersion).where(RubricVersion.exercise_id == exercise)
    ).all()
    first, second = versions[-2:]
    assert second.version == first.version + 1
    assert second.confirmed_at is not None
    assert second.rubric == {**first.rubric, "clarification": RULE}
    session.close()
    same: Response = regrade(client, exercise)
    assert (same.status_code, same.json()["code"]) == (409, "comment_unchanged")


def test_a_comment_for_some_answers_is_their_note_and_changes_nobody_else(
    exam: Ready, client: TestClient, graded: list[Json], work: Work
) -> None:
    exercise: int = exam.exercises[1]
    named, noted, other = of_exercise(client, graded, exercise)
    assert save(client, noted, "It says x = 5.").status_code == 200
    before: int = grade_id(client, other)
    assert regrade(client, exercise, sheet_ids=[named, noted]).status_code == 201
    grader = Recorder()
    work(grader)

    assert len(grader.requests) == 2
    assert not any(RULE in exercise_text(request) for request in grader.requests)
    assert detail(client, named)["grade"]["teacher_context"] == RULE
    assert detail(client, noted)["grade"]["teacher_context"] == f"It says x = 5.\n{RULE}"
    assert grade_id(client, other) == before
    assert detail(client, other)["answer"]["state"] == "graded"
    assert comparison(client, exercise)["clarification"] == ""


def test_what_a_regrade_refuses(exam: Ready, client: TestClient, graded: list[Json]) -> None:
    exercise, other = exam.exercises[:2]
    [blank] = [
        a["sheet_id"]
        for a in client.get(url=f"/api/exercises/{exercise}/results").json()["answers"]
        if a["state"] == "blank"
    ]
    elsewhere: int = of_exercise(client, graded, other)[0]
    student: Json = detail(client, elsewhere)["answer"]["student"]
    cases: list[tuple[Response, int, str]] = [
        (regrade(client, exercise, sheet_ids=[blank]), 409, "answer_blank"),
        (regrade(client, exercise, sheet_ids=[elsewhere]), 404, "answer_sheet_not_found"),
        (regrade(client, exercise, f"{student['last_name']} is right."), 409, "note_names_student"),
        (regrade(client, 9999), 404, "exercise_not_found"),
    ]
    for response, status, code in cases:
        assert (response.status_code, response.json()["code"]) == (status, code)
    assert regrade(client, exercise, "   ").status_code == 422
    assert overview(client, exam.id)["regrades"] == []  # nothing was started or changed
    assert comparison(client, exercise)["clarification"] == ""


def test_calibration_examples_still_count_after_a_comment(
    exam: Ready, client: TestClient, work: Work, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(calibration, "MIN_ANSWERS", 2)
    switch_on(client, exam)
    for exercise in suggest(client, exam.id)["exercises"]:
        for example in exercise["examples"]:
            grade_example(client, example["id"], full_points(exercise))
    assert start(client, exam.id).status_code == 201
    work(Recorder())
    assert regrade(client, exam.exercises[1]).status_code == 201
    grader = Recorder()
    work(grader)
    assert grader.requests
    assert all("## Example 1" in exercise_text(request) for request in grader.requests)
    assert start(client, exam.id).status_code == 201  # not `calibration_not_ready`


# ---- Full points directly ----------------------------------------------------------------------


def test_full_points_on_one_criterion_keep_the_rest_open_to_check(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    exercise: int = exam.exercises[1]
    first: str = criteria_of(client, exercise)[0]
    sheets: list[int] = of_exercise(client, graded, exercise)
    before: dict[int, Json] = {s: detail(client, s) for s in sheets}
    states: dict[int, str | None] = {s: state(client, exam, s) for s in sheets}
    gaining: list[int] = [s for s in sheets if missing(before[s])]
    assert gaining, "the fake grader gives somebody less than full points"

    done: Json = give(client, exercise, [first], comment=" Any loop is fine. ").json()
    assert len(done["own_grade_ids"]) == len(gaining)
    for sheet in sheets:
        after: Json = detail(client, sheet)
        if sheet not in gaining:
            assert after["own_grade"] is None
            continue
        ai: Json = before[sheet]["grade"]
        mine: Json = after["own_grade"]
        assert mine["breakdown"][0]["points"] == mine["breakdown"][0]["max_points"]
        assert mine["breakdown"][0]["comment"] == "Any loop is fine."
        assert mine["breakdown"][1:] == ai["breakdown"][1:]  # points and comments
        assert (mine["feedback"], mine["reason"]) == (ai["feedback"], "rubric_unclear")
        assert after["answer"]["points"] > ai["points"]
        assert state(client, exam, sheet) == states[sheet]  # still to check, if it was

    to_check: list[int] = [s for s in gaining if states[s] == "open"]
    for sheet in to_check:
        assert approve(client, exam.id, before[sheet]["grade"]["id"]).status_code == 200
        assert state(client, exam, sheet) == "overridden"
        assert detail(client, sheet)["own_grade"] is not None

    again: Response = give(client, exercise, [first])
    assert (again.status_code, again.json()["code"]) == (409, "nobody_gains")

    url: str = f"/api/exams/{exam.id}/review/own-grades/take-back"
    back: Response = client.post(url=url, json={"own_grade_ids": done["own_grade_ids"]})
    assert back.status_code == 200
    for sheet in sheets:
        assert detail(client, sheet)["answer"] == before[sheet]["answer"]
    actions: list[str] = list(session.scalars(select(AuditEvent.action)))
    assert actions.count("taken_back") == len(gaining)
    session.close()
    gone: Response = client.post(url=url, json={"own_grade_ids": done["own_grade_ids"]})
    assert gone.status_code == 404


def state(client: TestClient, exam: Ready, sheet_id: int) -> str | None:
    found: Json | None = item(client, exam.id, sheet_id)
    return None if found is None else str(found["state"])


def missing(shown: Json) -> bool:
    """Points on the first criterion."""
    first: Json = shown["grade"]["breakdown"][0]
    return bool(first["points"] < first["max_points"])


@pytest.mark.parametrize("blank", [False, True])
def test_full_points_on_the_whole_exercise_settle_it(
    exam: Ready, client: TestClient, graded: list[Json], blank: bool
) -> None:
    exercise: int = exam.exercises[0]
    sheets: list[int] = of_exercise(client, graded, exercise)
    maximum = float(detail(client, sheets[0])["max_points"])
    lowered: int = sheets[0]
    assert own(client, lowered, breakdown=zero(client, lowered)).status_code == 201
    given: Response = give(client, exercise, criteria_of(client, exercise), blank=blank)
    assert given.status_code == 201
    answers: Json = client.get(url=f"/api/exercises/{exercise}/results").json()["answers"]
    for answer in answers:
        expected: float = 0 if answer["state"] == "blank" and not blank else maximum
        assert answer["points"] == expected  # also where the teacher had given fewer
        if answer["own"]:
            assert state(client, exam, answer["sheet_id"]) == "overridden"
    [untouched] = [a for a in answers if a["state"] == "blank"]
    assert untouched["own"] == blank


def test_full_points_only_for_the_named_and_nothing_replaced_is_taken_back(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    exercise: int = exam.exercises[1]
    named, other = of_exercise(client, graded, exercise)[:2]
    criteria: list[str] = criteria_of(client, exercise)
    assert own(client, named, breakdown=zero(client, named)).status_code == 201
    before: Json = detail(client, other)["answer"]
    given: Json = give(client, exercise, criteria, sheet_ids=[named]).json()
    assert detail(client, other)["answer"] == before
    assert own(client, named, breakdown=zero(client, named)).status_code == 201
    refused: Response = client.post(
        url=f"/api/exams/{exam.id}/review/own-grades/take-back",
        json={"own_grade_ids": given["own_grade_ids"]},
    )
    assert (refused.status_code, refused.json()["code"]) == (409, "points_replaced")
    assert detail(client, named)["answer"]["points"] == 0


def test_what_full_points_refuse(exam: Ready, client: TestClient, graded: list[Json]) -> None:
    exercise: int = exam.exercises[1]
    sheet: int = of_exercise(client, graded, exercise)[0]
    criteria: list[str] = criteria_of(client, exercise)
    unknown: Response = give(client, exercise, ["nope"])
    assert (unknown.status_code, unknown.json()["code"]) == (409, "criterion_unknown")
    assert save(client, sheet, "It says x = 5.").status_code == 200  # its grade is out of date
    stale: Response = give(client, exercise, criteria)
    assert (stale.status_code, stale.json()["code"]) == (409, "grade_out_of_date")
