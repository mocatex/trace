"""Calibration examples (M10 step 2): with the exam's setting on, TRACE suggests answers per
exercise; the teacher swaps, removes (down to 2) and grades them. A run starts only once every
exercise's examples are graded; the AI gets them in every call of the exercise (picture, the
teacher's points, the comment), never by pseudonym, and grades the examples too, each without
itself; the AI's points count. Changing an example makes the exercise's AI grades out of
date."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.integration.test_grading import progress, start, status_of
from tests.integration.test_pseudonymization import Ready
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GradeRequest,
    ImageBlock,
    TextBlock,
)
from trace_app.llm.fake import FakeBackend, FakeSettings
from trace_app.services import calibration

type Json = Any


class Recorder:
    """Grades like the fake grader (always a valid result) and keeps every grading request."""

    name: str = "fake"

    def __init__(self) -> None:
        self.requests: list[GradeRequest] = []
        self.fake = FakeBackend(lambda: FakeSettings(invalid_percent=0, flag_percent=0))

    def grade(self, request: GradeRequest) -> GradeReply:
        self.requests.append(request)
        return self.fake.grade(request)

    def ask(self, request: AiRequest) -> GradeReply:
        return self.fake.ask(request)


@pytest.fixture
def few(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixture's exercises have 2 and 3 written answers; examples need 5 for real."""
    monkeypatch.setattr(calibration, "MIN_ANSWERS", 2)


def switch_on(client: TestClient, exam: Ready) -> None:
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    found: Json = client.get(url=f"/api/exams/{exam.id}").json()
    fields = ("title", "exam_date", "language", "exam_code", "grade_scale", "is_evaluation")
    body: Json = {k: found[k] for k in fields} | {
        "settings": found["settings"] | {"calibration": True}
    }
    assert client.put(url=f"/api/exams/{exam.id}", json=body).status_code == 200
    assert exam.confirm().status_code == 200


def suggest(client: TestClient, exam_id: int) -> Json:
    response = client.post(url=f"/api/exams/{exam_id}/calibration/suggestions")
    assert response.status_code == 200, response.json()
    return response.json()


def full_points(exercise: Json, minus: float = 0) -> dict[str, float]:
    """Every criterion at its maximum; the first one `minus` points less."""
    points: dict[str, float] = {c["id"]: c["max_points"] for c in exercise["criteria"]}
    first: str = str(exercise["criteria"][0]["id"])
    points[first] -= minus
    return points


def grade_example(client: TestClient, example_id: int, points: Json, comment: str = "") -> Json:
    return client.put(
        url=f"/api/calibration-examples/{example_id}", json={"points": points, "comment": comment}
    )


def test_off_by_default_nothing_to_do(exam: Ready, client: TestClient) -> None:
    assert client.get(url=f"/api/exams/{exam.id}/calibration").json() == {
        "on": False,
        "exercises": [],
    }
    assert progress(client, exam.id)["calibration"] == {"on": False, "needed": 0, "ready": 0}
    response = client.post(url=f"/api/exams/{exam.id}/calibration/suggestions")
    assert response.json()["code"] == "calibration_off"


def test_suggested_swapped_removed_and_graded_before_the_run(
    exam: Ready, client: TestClient, few: None
) -> None:
    switch_on(client, exam)
    found: Json = suggest(client, exam.id)
    first, second = found["exercises"]
    # Never a blank answer: exercise 1 has two written answers, exercise 2 three.
    assert [len(e["examples"]) for e in found["exercises"]] == [2, 3]
    assert all(x["answer"]["example"] for e in (first, second) for x in e["examples"])
    assert suggest(client, exam.id) == found  # already suggested: nothing changes
    assert progress(client, exam.id)["calibration"] == {"on": True, "needed": 2, "ready": 0}
    assert start(client, exam.id).json()["code"] == "calibration_not_ready"

    # Exercise 1's both answers are examples: none to swap in, none to remove.
    one: int = int(first["examples"][0]["id"])
    assert client.post(url=f"/api/calibration-examples/{one}/swap").json()["code"] == (
        "no_other_answer"
    )
    assert client.delete(url=f"/api/calibration-examples/{one}").json()["code"] == (
        "too_few_examples"
    )
    # Exercise 2 keeps 2; the freed answer can be swapped in, without the old points.
    gone, kept, other = (x["id"] for x in second["examples"])
    assert client.delete(url=f"/api/calibration-examples/{gone}").status_code == 204
    assert grade_example(client, other, full_points(second)).status_code == 200
    swapped: Json = client.post(url=f"/api/calibration-examples/{other}/swap").json()
    assert swapped["graded"] is False
    assert swapped["points"] == {}

    # Points that don't fit the rubric are refused.
    wrong: Json = grade_example(client, one, full_points(first, minus=-1))  # above the maximum
    assert wrong.json()["code"] == "points_invalid"
    for example in first["examples"]:
        assert grade_example(client, example["id"], full_points(first, minus=1)).status_code == 200
    graded: Json = grade_example(client, kept, full_points(second), comment="Fully right.")
    assert graded.json()["graded"] is True
    assert grade_example(client, swapped["id"], full_points(second, minus=0.5)).status_code == 200
    assert progress(client, exam.id)["calibration"] == {"on": True, "needed": 2, "ready": 2}
    assert start(client, exam.id).status_code == 201


def test_the_ai_gets_the_examples_and_grades_them_too_without_themselves(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    few: None,
) -> None:
    switch_on(client, exam)
    first, second = suggest(client, exam.id)["exercises"]
    for example in first["examples"]:
        assert grade_example(client, example["id"], full_points(first)).status_code == 200
    gone, *kept = second["examples"]
    assert client.delete(url=f"/api/calibration-examples/{gone['id']}").status_code == 204
    for example in kept:
        response = grade_example(
            client, example["id"], full_points(second, minus=1), comment="Missing the unit."
        )
        assert response.status_code == 200

    grader = Recorder()
    assert start(client, exam.id).status_code == 201
    grade_with(grader)
    # Every written answer is graded, the examples too.
    by_pseudonym: dict[str, GradeRequest] = {r.pseudonym: r for r in grader.requests}
    assert len(grader.requests) == 5

    def text(request: GradeRequest) -> str:
        return "".join(b.text for b in request.exercise if isinstance(b, TextBlock))

    texts: str = text(by_pseudonym[gone["answer"]["pseudonym"]])
    assert "# How the teacher grades this exercise: 2 examples" in texts
    assert "## Example 2:" in texts
    assert "The teacher's note: Missing the unit." in texts
    assert (
        sum(isinstance(b, ImageBlock) for b in by_pseudonym[gone["answer"]["pseudonym"]].exercise)
        >= 2
    )
    for example in kept:  # never by pseudonym
        assert example["answer"]["pseudonym"] not in texts
    # An example is graded with the other examples, never with itself.
    own: str = text(by_pseudonym[kept[0]["answer"]["pseudonym"]])
    assert "# How the teacher grades this exercise: 1 example\n" in own
    assert "## Example 2:" not in own

    assert status_of(client, exam.id) == "review"
    counts: Json = progress(client, exam.id)
    assert (counts["graded"], counts["blank"], counts["open"]) == (5, 1, 0)
    answers: Json = client.get(url=f"/api/exercises/{second['exercise_id']}/results")
    example_results: list[Json] = [a for a in answers.json()["answers"] if a["example"]]
    assert len(example_results) == 2
    assert all(a["state"] == "graded" for a in example_results)  # the AI's result counts
    detail: Json = client.get(
        url=f"/api/answer-sheets/{example_results[0]['sheet_id']}/result"
    ).json()
    assert detail["grade"]["feedback"]  # the AI's full result
    assert detail["answer"]["points"] == detail["grade"]["points"]
    assert detail["example"]["comment"] == "Missing the unit."
    assert detail["example"]["points"] == second["max_points"] - 1


def test_changing_an_example_makes_the_exercise_s_grades_out_of_date(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    few: None,
) -> None:
    switch_on(client, exam)
    first, second = suggest(client, exam.id)["exercises"]
    gone, *kept = second["examples"]
    assert client.delete(url=f"/api/calibration-examples/{gone['id']}").status_code == 204
    for exercise, examples in ((first, first["examples"]), (second, kept)):
        for example in examples:
            assert grade_example(client, example["id"], full_points(exercise)).status_code == 200
    assert start(client, exam.id).status_code == 201
    grade_with(Recorder())
    assert progress(client, exam.id)["graded"] == 5

    # Back to grading: a new comment on one example of exercise 2.
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    assert exam.confirm().status_code == 200
    assert progress(client, exam.id)["stale"] == 0
    response = grade_example(client, kept[0]["id"], full_points(second), comment="Now with a note.")
    assert response.status_code == 200
    counts: Json = progress(client, exam.id)
    assert (counts["graded"], counts["stale"]) == (2, 3)  # exercise 2's answers only
    grader = Recorder()
    assert start(client, exam.id).status_code == 201
    grade_with(grader)
    assert len(grader.requests) == 3
    assert progress(client, exam.id)["graded"] == 5


def test_examples_are_fixed_while_a_run_is_on_its_way(
    exam: Ready, client: TestClient, few: None
) -> None:
    switch_on(client, exam)
    first, second = suggest(client, exam.id)["exercises"]
    for exercise in (first, second):
        for example in exercise["examples"]:
            assert grade_example(client, example["id"], full_points(exercise)).status_code == 200
    assert start(client, exam.id).status_code == 201
    response = grade_example(client, first["examples"][0]["id"], full_points(first, minus=1))
    assert response.json()["code"] == "grading_running"


def test_a_comment_naming_a_student_is_refused(exam: Ready, client: TestClient, few: None) -> None:
    switch_on(client, exam)
    first: Json = suggest(client, exam.id)["exercises"][0]
    student: Json = client.get(url=f"/api/exams/{exam.id}/matching").json()["students"][0]
    refused = grade_example(
        client,
        first["examples"][0]["id"],
        full_points(first),
        comment=f"{student['first_name']} forgot the unit.",
    )
    assert refused.json()["code"] == "note_names_student"
    assert suggest(client, exam.id)["exercises"][0]["examples"][0]["graded"] is False


def test_an_example_marked_blank_since_gives_its_place_to_another_answer(
    exam: Ready, client: TestClient, few: None
) -> None:
    switch_on(client, exam)
    second: Json = suggest(client, exam.id)["exercises"][1]
    gone, blank, kept = second["examples"]
    assert client.delete(url=f"/api/calibration-examples/{gone['id']}").status_code == 204
    for example in (blank, kept):
        assert grade_example(client, example["id"], full_points(second)).status_code == 200
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    marked = client.put(
        url=f"/api/answer-sheets/{blank['answer']['sheet_id']}/blank", json={"blank": True}
    )
    assert marked.status_code == 200
    assert exam.confirm().status_code == 200

    found: Json = client.get(url=f"/api/exams/{exam.id}/calibration").json()["exercises"][1]
    assert [e["id"] for e in found["examples"]] == [kept["id"]]
    assert found["ready"] is False
    topped_up: Json = suggest(client, exam.id)["exercises"][1]["examples"]
    assert [e["answer"]["sheet_id"] for e in topped_up] == [
        kept["answer"]["sheet_id"],
        gone["answer"]["sheet_id"],
    ]
    assert [e["graded"] for e in topped_up] == [True, False]
