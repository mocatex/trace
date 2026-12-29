"""Approving AI grades, entering own points and seeing observations (M11 steps 2 and 3). An
approval is for one AI grade: a newer one has to be checked again. Own points stay the answer's
result, whatever the AI says later. Decisions are never changed, only added to."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.integration.test_cohort import Cohort
from tests.integration.test_grading import sheets, start
from tests.integration.test_pseudonymization import Ready
from tests.integration.test_teacher_notes import Recorder, detail, graded, save, work
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.review import HumanGrade, ReviewItem
from trace_app.llm.backend import GraderBackend
from trace_app.services import cohort

type Json = Any

__all__: list[str] = ["graded", "work"]  # fixtures


def overview(client: TestClient, exam_id: int) -> Json:
    return client.get(url=f"/api/exams/{exam_id}/review").json()


def item(client: TestClient, exam_id: int, sheet_id: int) -> Json | None:
    return next((i for i in overview(client, exam_id)["items"] if i["sheet_id"] == sheet_id), None)


def approve(client: TestClient, exam_id: int, *grades: int) -> Response:
    return client.post(url=f"/api/exams/{exam_id}/review/approve", json={"grade_ids": grades})


def own(client: TestClient, sheet_id: int, **changed: Json) -> Response:
    """Own points for the answer: the AI's, but none for the first criterion."""
    grade: Json = detail(client, sheet_id)["grade"]
    breakdown: Json = {
        c["criterion_id"]: {"points": c["points"], "comment": c["comment"]}
        for c in grade["breakdown"]
    }
    first: str = next(iter(breakdown))
    breakdown[first] = {"points": 0, "comment": " Not what was asked. "}
    body: Json = {
        "ai_grade_id": grade["id"],
        "breakdown": breakdown,
        "feedback": "Read the task again.",
        "reason": "too_generous",
        "note": "Same as copy 2",
    }
    return client.post(url=f"/api/answer-sheets/{sheet_id}/own-grade", json=body | changed)


def scored(client: TestClient, answers: list[Json]) -> int:
    """An answer whose first criterion got points from the AI."""
    return next(
        int(a["sheet_id"])
        for a in answers
        if detail(client, a["sheet_id"])["grade"]["breakdown"][0]["points"] > 0
    )


def test_approving_the_review_set_and_taking_one_back(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    before: Json = overview(client, exam.id)
    assert [i["state"] for i in before["items"]] == ["open"] * len(before["items"])
    assert {i["reason"] for i in before["items"]} == {"flag", "sample"}
    grades: list[int] = [i["grade_id"] for i in before["items"]]

    done: Json = approve(client, exam.id, *grades).json()
    assert {i["state"] for i in done["items"]} == {"approved"}
    assert approve(client, exam.id, *grades).status_code == 200  # again: nothing new
    kept: list[ReviewItem] = list(session.scalars(select(ReviewItem)))
    assert sorted(i.ai_grade_id for i in kept) == sorted(grades)
    assert {i.reason for i in kept} == {"flag", "sample"}
    session.close()

    back: Json = client.post(
        url=f"/api/exams/{exam.id}/review/take-back", json={"grade_ids": grades[:1]}
    ).json()
    assert sum(i["state"] == "open" for i in back["items"]) == 1
    actions: list[str] = list(session.scalars(select(AuditEvent.action)))
    assert actions.count("grades_approved") == actions.count("approvals_taken_back") == 1


def test_a_new_ai_grade_reopens_an_approval_but_not_own_points(
    exam: Ready,
    client: TestClient,
    graded: list[Json],
    work: Callable[[GraderBackend], None],
) -> None:
    approved: int = int(graded[0]["sheet_id"])
    overridden: int = scored(client, graded[1:])
    first: int = int(detail(client, approved)["grade"]["id"])
    assert approve(client, exam.id, first).status_code == 200
    assert own(client, overridden).status_code == 201
    points: float = float(detail(client, overridden)["answer"]["points"])

    for sheet in (approved, overridden):
        assert save(client, sheet, "It says x = 5.").status_code == 200
        assert client.post(url=f"/api/answer-sheets/{sheet}/regrade").status_code == 201
    work(Recorder())

    again: int = int(detail(client, approved)["grade"]["id"])
    assert again != first
    found: Json | None = item(client, exam.id, approved)
    assert found is None or found["state"] == "open"  # None: it isn't in the review set
    refused: Response = approve(client, exam.id, first)
    assert (refused.status_code, refused.json()["code"]) == (409, "grade_replaced")
    after: Json = detail(client, overridden)
    assert (after["answer"]["points"], after["answer"]["own"]) == (points, True)
    kept: Json | None = item(client, exam.id, overridden)
    assert kept is not None
    assert kept["state"] == "overridden"


def test_own_points_are_the_result_and_the_ai_grade_stays(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    sheet: int = scored(client, graded)
    before: Json = detail(client, sheet)
    assert before["own_grade"] is None
    after: Json = own(client, sheet).json()
    assert after["grade"] == before["grade"]
    given: Json = after["own_grade"]
    rest: float = sum(float(c["points"]) for c in before["grade"]["breakdown"][1:])
    assert given["points"] == after["answer"]["points"] == rest
    assert given["breakdown"][0]["comment"] == "Not what was asked."
    assert given["breakdown"][0]["description"] == before["grade"]["breakdown"][0]["description"]
    assert (given["reason"], given["note"]) == ("too_generous", "Same as copy 2")

    # Entered again: a second row, and the latest one counts. The points are the AI's again,
    # so there is no reason to give.
    unchanged: Json = {
        c["criterion_id"]: {"points": c["points"], "comment": ""}
        for c in before["grade"]["breakdown"]
    }
    second: Json = own(client, sheet, breakdown=unchanged, reason=None).json()
    assert second["answer"]["points"] == before["answer"]["points"]
    assert second["own_grade"]["reason"] is None
    assert len(list(session.scalars(select(HumanGrade)))) == 2
    session.close()
    refused: Response = approve(client, exam.id, before["grade"]["id"])
    assert refused.json()["code"] == "answer_has_own_points"


def test_own_points_of_one_answer_can_be_taken_back(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    sheet: int = scored(client, graded)
    before: Json = detail(client, sheet)
    assert approve(client, exam.id, before["grade"]["id"]).status_code == 200
    given: Json = own(client, sheet).json()
    back: Response = client.post(
        url=f"/api/exams/{exam.id}/review/own-grades/take-back",
        json={"own_grade_ids": [given["own_grade"]["id"]]},
    )
    assert back.status_code == 200
    assert detail(client, sheet)["answer"] == before["answer"]
    approved: Json | None = item(client, exam.id, sheet)
    assert approved is not None
    assert approved["state"] == "approved"  # as before the own points


def test_own_points_count_in_the_exercise_average(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    exercise, _other = exam.exercises
    url: str = f"/api/exercises/{exercise}/results"
    answers: Json = client.get(url=url).json()["answers"]
    sheet: int = scored(client, [a for a in answers if a["state"] == "graded"])

    def mean() -> float:
        results: Json = client.get(url=f"/api/exams/{exam.id}/grading/results").json()
        return next(float(e["mean_points"]) for e in results if e["exercise_id"] == exercise)

    before: float = mean()
    assert own(client, sheet).status_code == 201
    assert mean() < before
    now: Json = client.get(url=url).json()["answers"]
    assert [a["sheet_id"] for a in now if a["own"]] == [sheet]


def test_a_blank_answer_can_get_own_points_without_a_reason(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    blank: int = int(sheets(client, exam.copies[0])[0]["id"])
    grade: Json = detail(client, blank)["grade"]
    assert grade["outcome"] == "blank"
    points: Json = {c["criterion_id"]: {"points": c["max_points"]} for c in grade["breakdown"]}
    saved: Response = own(client, blank, breakdown=points, reason=None)
    assert saved.status_code == 201, saved.json()
    assert saved.json()["answer"]["points"] == sum(c["max_points"] for c in grade["breakdown"])


def test_what_own_points_need(client: TestClient, graded: list[Json]) -> None:
    sheet: int = scored(client, graded)
    assert own(client, sheet, reason=None).json()["code"] == "reason_missing"
    assert own(client, sheet, breakdown={}).json()["code"] == "points_invalid"
    assert own(client, sheet, ai_grade_id=99999).json()["code"] == "grade_replaced"
    assert own(client, sheet, reason="tired").status_code == 422
    assert detail(client, sheet)["own_grade"] is None


def test_a_grade_that_is_out_of_date_or_failed_cannot_be_approved(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    stale, other = int(graded[0]["sheet_id"]), int(graded[1]["sheet_id"])
    assert save(client, stale, "It says x = 5.").status_code == 200
    ids: list[int] = [detail(client, s)["grade"]["id"] for s in (stale, other)]
    criteria: Json = detail(client, other)["grade"]["breakdown"]
    breakdown: Json = {c["criterion_id"]: {"points": 0} for c in criteria}
    refused: Response = approve(client, exam.id, *ids)
    assert (refused.json()["code"], refused.json()["ids"]) == ("grade_out_of_date", ids[:1])
    found: Json | None = item(client, exam.id, other)
    assert found is None or found["state"] == "open"  # all or none

    last: AIGrade = session.get_one(entity=AIGrade, ident=ids[1])
    failed = AIGrade(
        answer_sheet_id=other,
        rubric_version_id=last.rubric_version_id,
        input_version=last.input_version,
        outcome="failed",
    )
    session.add(instance=failed)
    session.commit()
    failed_id: int = failed.id
    session.close()
    assert approve(client, exam.id, failed_id).json()["code"] == "grade_failed"
    assert own(client, stale).status_code == 201  # own points don't wait for the AI
    saved = client.post(
        url=f"/api/answer-sheets/{other}/own-grade",
        json={"ai_grade_id": failed_id, "breakdown": breakdown},
    )
    assert saved.status_code == 201, saved.json()


def test_only_while_the_exam_is_reviewed(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    sheet: int = scored(client, graded)
    grade: int = int(detail(client, sheet)["grade"]["id"])
    session.execute(update(Exam).values(is_evaluation=True))  # past exams have no review
    session.commit()
    session.close()
    assert approve(client, exam.id, grade).json()["code"] == "exam_not_in_review"
    assert own(client, sheet).json()["code"] == "exam_not_in_review"
    session.execute(update(Exam).values(is_evaluation=False))
    session.commit()
    session.close()
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    assert approve(client, exam.id, grade).json()["code"] == "exam_not_in_review"


def test_decisions_are_never_changed_and_go_with_a_changed_copy(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    sheet: int = scored(client, graded)
    copy: int = int(detail(client, sheet)["answer"]["copy_id"])
    assert own(client, sheet).status_code == 201
    for table, values in ((HumanGrade, {"note": "?"}), (ReviewItem, {"reason": None})):
        with pytest.raises(expected_exception=IntegrityError, match="never changed"):
            session.execute(update(table).values(values))
        session.rollback()
    session.close()

    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    aside: Response = client.post(
        url=f"/api/copies/{copy}/set-aside", params={"delete_grades": True}
    )
    assert aside.status_code == 200, aside.json()
    assert list(session.scalars(select(HumanGrade))) == []
    assert list(session.scalars(select(ReviewItem))) == []
    event: AuditEvent = session.scalars(
        select(AuditEvent).where(AuditEvent.action == "grades_deleted")
    ).one()
    assert event.payload["own_grades"] == 1


def test_the_overview_has_every_answer_and_the_criteria_for_own_points(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    exercises: Json = overview(client, exam.id)["exercises"]
    assert [e["exercise_id"] for e in exercises] == list(exam.exercises)
    for exercise in exercises:
        assert (
            exercise == client.get(url=f"/api/exercises/{exercise['exercise_id']}/results").json()
        )
    shown: Json = detail(client, graded[0]["sheet_id"])
    assert [c["id"] for c in shown["criteria"]] == [
        c["criterion_id"] for c in shown["grade"]["breakdown"]
    ]
    assert shown["point_step"] > 0


def test_an_answer_graded_by_hand_is_no_longer_to_do(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    sheet: int = int(graded[0]["sheet_id"])
    last: AIGrade = session.get_one(entity=AIGrade, ident=detail(client, sheet)["grade"]["id"])
    failed = AIGrade(
        answer_sheet_id=sheet,
        rubric_version_id=last.rubric_version_id,
        input_version=last.input_version,
        outcome="failed",
    )
    session.add(instance=failed)
    session.commit()
    failed_id: int = failed.id
    session.close()

    def by_hand() -> tuple[int, int]:
        results: Json = client.get(url=f"/api/exams/{exam.id}/grading/results").json()
        run: Json = client.get(url=f"/api/exams/{exam.id}/grading").json()
        return int(run["by_hand"]), sum(int(r["by_hand"]) for r in results)

    assert by_hand() == (1, 1)
    points: Json = {c["id"]: {"points": 0} for c in detail(client, sheet)["criteria"]}
    body: Json = {"ai_grade_id": failed_id, "breakdown": points}
    assert client.post(url=f"/api/answer-sheets/{sheet}/own-grade", json=body).status_code == 201
    assert by_hand() == (0, 0)


def test_seeing_an_observation(
    exam: Ready,
    client: TestClient,
    grade_with: Callable[[GraderBackend], None],
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cohort, "MIN_ANSWERS", 2)
    assert start(client, exam.id).status_code == 201
    grade_with(Cohort())
    first: Json = overview(client, exam.id)["exercises"][0]["observations"][0]
    assert first["acknowledged_at"] is None
    url: str = f"/api/exams/{exam.id}/review/observations"

    def seen(answer: Response) -> bool:
        assert answer.status_code == 200, answer.json()
        observation: Json = answer.json()["exercises"][0]["observations"][0]
        return observation["acknowledged_at"] is not None

    assert seen(client.put(url=f"{url}/{first['id']}", json={"seen": True}))
    assert seen(client.put(url=f"{url}/{first['id']}", json={"seen": True}))
    assert not seen(client.put(url=f"{url}/{first['id']}", json={"seen": False}))
    assert client.put(url=f"{url}/99999", json={"seen": True}).status_code == 404
    actions: list[str] = list(session.scalars(select(AuditEvent.action)))
    assert (actions.count("observation_seen"), actions.count("observation_unseen")) == (1, 1)


def test_totals_and_marks_of_the_copies(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    def total(copy_id: int) -> Json:
        return next(c for c in overview(client, exam.id)["copies"] if c["copy_id"] == copy_id)

    found: Json = overview(client, exam.id)
    assert [c["copy_id"] for c in found["copies"]] == exam.copies
    assert [a["id"] for a in found["absent"]] == [exam.students[3]]
    for copy in found["copies"]:
        points: float = float(
            sum(
                a["points"]
                for e in found["exercises"]
                for a in e["answers"]
                if a["copy_id"] == copy["copy_id"]
            )
        )
        assert copy["points"] == points
        assert (copy["max_points"], copy["missing"]) == (8, 0)
        assert copy["mark"] == pytest.approx(1 + 5 * points / 8, abs=0.005)

    # Own points count at once.
    sheet_id: int = scored(client, graded)
    answer: Json = next(a for a in graded if a["sheet_id"] == sheet_id)
    before: Json = total(answer["copy_id"])
    saved: Json = own(client, sheet_id).json()
    lost: float = float(answer["points"] - saved["own_grade"]["points"])
    assert total(answer["copy_id"])["points"] == before["points"] - lost

    # An answer whose grade is out of date has no points for now: no mark.
    other: Json = next(a for a in graded if a["copy_id"] != answer["copy_id"])
    before = total(other["copy_id"])
    assert save(client, other["sheet_id"], "It says x = 5.").is_success
    after: Json = total(other["copy_id"])
    assert (after["points"], after["missing"], after["mark"]) == (
        before["points"] - other["points"],
        1,
        None,
    )
