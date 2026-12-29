"""The student panel (M13 step 5b): one student's marks, reports and contested exercises."""

from typing import Any

from fastapi.testclient import TestClient

from tests.integration.test_final import finish
from tests.integration.test_gradebook import gradebook, set_weight
from tests.integration.test_pseudonymization import Ready
from tests.integration.test_release import checked, release
from tests.integration.test_teacher_notes import graded, work
from tests.integration.test_veto_regrades import compare, grade_again, other_points, points_of
from tests.integration.test_vetoes import REASON, hand_in, veto

type Json = Any

__all__: list[str] = ["checked", "graded", "work"]  # fixtures


def marks_of(client: TestClient, student_id: int) -> Json:
    found = client.get(url=f"/api/students/{student_id}/marks")
    assert found.status_code == 200, found.text
    return found.json()


def student_of(client: TestClient, exam_id: int, copy_id: int) -> int:
    copies: Json = client.get(url=f"/api/exams/{exam_id}/reports").json()["copies"]
    return int(next(c["student"]["id"] for c in copies if c["copy_id"] == copy_id))


def test_the_same_marks_as_in_the_gradebook(checked: Ready, client: TestClient) -> None:
    student: int = student_of(client, checked.id, checked.copies[0])
    [course] = marks_of(client, student)["courses"]
    assert [(e["exam"]["state"], e["result"]) for e in course["exams"]] == [("open", None)]
    assert (course["module"], course["missing"]) == (None, 0)

    release(client, checked.id)
    set_weight(client, checked.id, 2)
    book: Json = gradebook(client, checked.id)
    for row in book["rows"]:
        found: Json = marks_of(client, row["student"]["id"])
        assert found["student"] == row["student"]
        [course] = found["courses"]
        assert (course["module"], course["missing"]) == (row["module"], row["missing"])
        [entry] = course["exams"]
        assert entry["exam"] == book["exams"][0]
        if row["marks"]:
            assert entry["result"]["mark"] == row["marks"][str(checked.id)]
            assert not entry["result"]["final_report"]
        else:
            assert entry["result"] is None


def test_contested_exercises_show_only_once_compared(checked: Ready, client: TestClient) -> None:
    release(client, checked.id)
    copy: int = checked.copies[0]
    student: int = student_of(client, checked.id, copy)
    [item] = hand_in(client, checked.id, veto(client, copy, REASON)).json()["items"]
    old: Json = points_of(client, checked.id, item)

    def result() -> Json:
        return marks_of(client, student)["courses"][0]["exams"][0]["result"]

    assert (result()["contested"], result()["contested_open"]) == ([], 1)
    grade_again(client, item, other_points(old["points"]))
    assert (result()["contested"], result()["contested_open"]) == ([], 1)

    compare(client, checked.id)
    [contested] = result()["contested"]
    assert (contested["label"], contested["reason"]) == (item["exercise_label"], item["reason"])
    assert contested["before"] == old["points"]
    assert contested["after"] != contested["before"]
    assert result()["contested_open"] == 0

    finish(client, checked.id)
    assert result()["final_report"]


def test_nobody_elses_contested_exercises(checked: Ready, client: TestClient) -> None:
    release(client, checked.id)
    hand_in(client, checked.id, veto(client, checked.copies[0], REASON))
    other: int = student_of(client, checked.id, checked.copies[1])
    result: Json = marks_of(client, other)["courses"][0]["exams"][0]["result"]
    assert (result["contested"], result["contested_open"]) == ([], 0)


def test_an_unknown_student(client: TestClient) -> None:
    assert client.get(url="/api/students/999/marks").status_code == 404
