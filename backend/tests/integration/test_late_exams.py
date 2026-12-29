"""Late exams (M11 step 7): an absent student writes later, the same version or a new variant. The
variant can change while the others are reviewed, until its first scan arrives; the others'
grades, approvals and rubrics stay, only the late answers are graded, and all of them are in
the review set, since there's nothing to compare them with."""

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from tests.helpers import (
    add_student,
    answer,
    create_class,
    create_course,
    create_exam,
    create_module,
    mask,
    name_box,
    rubric_for,
    save_regions,
    sheets,
    upload_scans,
)
from tests.integration.test_grading import start, status_of
from tests.integration.test_pseudonymization import Ready, missing_of
from tests.integration.test_review_decisions import approve, overview
from tests.integration.test_teacher_notes import Recorder, graded, work
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.grading import AIGrade
from trace_app.llm.backend import GraderBackend

type Json = Any
type Work = Callable[[GraderBackend], None]

__all__: list[str] = ["graded", "work"]  # fixtures


def late_students(client: TestClient, exam_id: int) -> list[Json]:
    return client.get(url=f"/api/exams/{exam_id}/late-students").json()


def plan(client: TestClient, exam_id: int, students: list[int], form: int | None) -> Response:
    return client.put(
        url=f"/api/exams/{exam_id}/late-students", json={"student_ids": students, "form_id": form}
    )


def add_variant(client: TestClient, exam: Ready) -> Json:
    """Variant B for the absent student."""
    added: Response = client.post(
        url=f"/api/exams/{exam.id}/late-variants", json={"student_ids": [exam.students[3]]}
    )
    assert added.status_code == 201, added.json()
    return added.json()


def confirm_rubrics(client: TestClient, form: Json) -> None:
    for exercise in form["exercises"]:
        url: str = f"/api/exercises/{exercise['id']}/rubric-draft/confirm"
        assert client.post(url=url).status_code == 200


def late_scan(
    client: TestClient, exam: Ready, scan_sets: ScanSets, run_jobs: Callable[[], None], form: int
) -> int:
    """Back to the scans, the late student's PDF, matched to them; the new copy's id."""
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    folder, _ = scan_sets("singles")
    pdf = sorted(folder.glob("*.pdf"))[0]
    sent: Response = upload_scans(client, exam.id, [pdf], kind="per_student", form_id=form)
    assert sent.status_code == 201, sent.json()
    run_jobs()
    copies: Json = client.get(url=f"/api/exams/{exam.id}/matching").json()["copies"]
    [copy] = [c for c in copies if c["id"] not in exam.copies]
    matched: Response = client.put(
        url=f"/api/exams/{exam.id}/matches",
        json={"matches": [{"copy_id": copy["id"], "student_id": exam.students[3]}]},
    )
    assert matched.status_code == 200, matched.json()
    return int(copy["id"])


def grade_ids(session: Session) -> list[int]:
    found: list[int] = list(session.scalars(select(AIGrade.id).order_by(AIGrade.id)))
    session.close()
    return found


def test_planning_who_writes_later_and_taking_it_back(
    exam: Ready, client: TestClient, session: Session
) -> None:
    late: int = exam.students[3]
    [found] = late_students(client, exam.id)
    assert (found["id"], found["absent"], found["late_form_id"]) == (late, True, None)

    assert plan(client, exam.id, [late], exam.form).status_code == 204
    assert late_students(client, exam.id)[0]["late_form_id"] == exam.form
    assert status_of(client, exam.id) == "grading"  # nothing else changes
    assert plan(client, exam.id, [late], None).status_code == 204
    [found] = late_students(client, exam.id)
    assert (found["absent"], found["late_form_id"]) == (True, None)  # just absent again

    refused: Response = plan(client, exam.id, [late, exam.students[0]], exam.form)
    assert (refused.status_code, refused.json()["code"]) == (409, "student_has_copy")
    refused = plan(client, exam.id, [9999], exam.form)
    assert (refused.status_code, refused.json()["code"]) == (409, "student_not_in_class")
    assert plan(client, exam.id, [late], 9999).status_code == 404
    assert late_students(client, exam.id)[0]["late_form_id"] is None
    actions: list[str] = list(session.scalars(select(AuditEvent.action)))
    assert actions.count("late_exam_planned") == actions.count("late_exam_cancelled") == 1


def test_a_late_variant_can_change_during_the_review_and_nothing_else(
    exam: Ready, client: TestClient, graded: list[Json], session: Session
) -> None:
    before: Json = overview(client, exam.id)
    grades: list[int] = grade_ids(session)

    after: Json = add_variant(client, exam)

    assert (after["status"], after["mode"]) == ("review", "variants")
    [first, second] = after["forms"]
    assert (first["label"], first["in_preparation"]) == ("A", False)
    assert (second["label"], second["in_preparation"]) == ("B", True)
    assert (after["open_rubrics"], after["totals_differ"]) == (0, False)  # B isn't asked for yet
    assert late_students(client, exam.id)[0]["late_form_id"] == second["id"]

    new: int = int(second["exercises"][0]["id"])
    draft: str = "rubric-draft"
    assert client.put(url=f"/api/exercises/{new}/{draft}", json=rubric_for(4)).status_code == 200
    assert client.post(url=f"/api/exercises/{new}/{draft}/confirm").status_code == 200
    body: Json = {"label": "3", "max_points": 2, "task": "Another one", "sample_solution": ""}
    added: Response = client.post(url=f"/api/forms/{second['id']}/exercises", json=body)
    assert added.status_code == 201, added.json()
    assert client.post(url="/api/exercises/delete", json={"ids": [new]}).status_code == 204

    old: int = exam.exercises[0]
    locked: list[Response] = [
        client.put(url=f"/api/exercises/{old}/{draft}", json=rubric_for(4)),
        client.post(url=f"/api/forms/{exam.form}/exercises", json=body),
        client.post(url="/api/exercises/delete", json={"ids": [old]}),
        client.post(url="/api/forms/delete", json={"ids": [exam.form]}),
        client.post(url=f"/api/exams/{exam.id}/variants", json={}),
    ]
    assert [r.json()["code"] for r in locked] == ["exam_locked"] + ["exam_structure_locked"] * 4

    assert overview(client, exam.id) == before  # the same answers to check, no exercise of B
    results: Json = client.get(url=f"/api/exams/{exam.id}/grading/results").json()
    assert [r["exercise_id"] for r in results] == exam.exercises
    assert grade_ids(session) == grades


def test_removing_the_late_variant_makes_it_a_class_exam_again(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    form: Json = add_variant(client, exam)["forms"][1]
    assert client.post(url="/api/forms/delete", json={"ids": [form["id"]]}).status_code == 204
    now: Json = client.get(url=f"/api/exams/{exam.id}").json()
    assert (now["mode"], now["status"], len(now["forms"])) == ("class", "review", 1)
    assert now["forms"][0]["marker_code"] == now["exam_code"]
    [found] = late_students(client, exam.id)
    assert (found["absent"], found["late_form_id"]) == (True, None)


def test_the_late_variant_is_graded_alone_and_checked_as_a_whole(
    exam: Ready,
    client: TestClient,
    graded: list[Json],
    work: Work,
    scan_sets: ScanSets,
    run_jobs: Callable[[], None],
    session: Session,
) -> None:
    items: Json = overview(client, exam.id)["items"]
    assert approve(client, exam.id, *[i["grade_id"] for i in items]).status_code == 200
    grades: list[int] = grade_ids(session)
    form: Json = add_variant(client, exam)["forms"][1]
    copy: int = late_scan(client, exam, scan_sets, run_jobs, form["id"])

    assert late_students(client, exam.id) == []  # they have a copy: not absent any more
    now: Json = client.get(url=f"/api/exams/{exam.id}").json()
    assert now["forms"][1]["in_preparation"] is False
    refused: Response = client.post(url="/api/forms/delete", json={"ids": [form["id"]]})
    assert (refused.status_code, refused.json()["code"]) == (409, "exam_structure_locked")
    assert missing_of(exam.confirm()) == ["name_box_missing", "regions_missing", "rubrics_open"]
    first, second = (e["id"] for e in form["exercises"])
    save_regions(client, form["id"], [answer(first, page=1), answer(second, page=2), name_box()])
    confirm_rubrics(client, form)
    for sheet in sheets(client, copy):
        url: str = f"/api/answer-sheets/{sheet['id']}/blank"
        assert client.put(url=url, json={"blank": False}).status_code == 200
    assert exam.confirm().status_code == 200
    assert start(client, exam.id).status_code == 201
    grader = Recorder()
    work(grader)

    assert status_of(client, exam.id) == "review"
    assert len(grader.requests) == 2  # the late student's answers only
    assert grade_ids(session)[: len(grades)] == grades
    after: Json = {i["sheet_id"]: i for i in overview(client, exam.id)["items"]}
    assert all(after[i["sheet_id"]]["state"] == "approved" for i in items)
    late: list[Json] = [i for i in after.values() if i["copy_id"] == copy]
    assert [i["reason"] for i in late] == ["few_answers"] * 2
    assert approve(client, exam.id, *[i["grade_id"] for i in late]).status_code == 200


def test_the_same_version_later_grades_only_the_new_copy(
    exam: Ready,
    client: TestClient,
    graded: list[Json],
    work: Work,
    scan_sets: ScanSets,
    run_jobs: Callable[[], None],
    session: Session,
) -> None:
    grades: list[int] = grade_ids(session)
    assert plan(client, exam.id, [exam.students[3]], exam.form).status_code == 204
    copy: int = late_scan(client, exam, scan_sets, run_jobs, exam.form)
    assert exam.confirm().status_code == 200  # regions and rubrics are there already
    assert start(client, exam.id).status_code == 201
    work(Recorder())
    assert status_of(client, exam.id) == "review"
    assert grade_ids(session)[: len(grades)] == grades
    assert len(grade_ids(session)) == len(grades) + 2
    totals: Json = overview(client, exam.id)["copies"]
    assert copy in {c["copy_id"] for c in totals}


def test_a_variant_in_preparation_does_not_hold_up_another_late_scan(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    before: Json = client.get(url=f"/api/exams/{exam.id}/grading").json()["cohort"]
    add_variant(client, exam)
    assert client.get(url=f"/api/exams/{exam.id}/grading").json()["cohort"] == before
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    assert exam.confirm().status_code == 200  # B's rubrics are drafts still: not needed yet


def test_a_late_variant_may_be_longer_than_the_class_exam(
    exam: Ready,
    client: TestClient,
    graded: list[Json],
    scan_sets: ScanSets,
    run_jobs: Callable[[], None],
) -> None:
    """Its regions may go on every page its copies have; the class exam's not."""
    form: int = int(add_variant(client, exam)["forms"][1]["id"])
    assert client.post(url=f"/api/exams/{exam.id}/back-to-scans").status_code == 200
    folder, _ = scan_sets("clean")  # several copies in one PDF: as one student's, a long copy
    [pdf] = folder.glob("*.pdf")
    sent: Response = upload_scans(client, exam.id, [pdf], kind="per_student", form_id=form)
    assert sent.status_code == 201, sent.json()
    run_jobs()
    long: Json = client.get(url=f"/api/exams/{exam.id}/matching").json()["copies"][-1]
    pages: int = len(long["page_ids"])
    assert pages > 3

    save_regions(client, form, [mask(page=pages)])
    for form_id, page in ((form, pages + 1), (exam.form, 4)):
        outside: Response = client.put(
            url=f"/api/forms/{form_id}/regions", json={"regions": [mask(page=page)]}
        )
        assert (outside.status_code, outside.json()["code"]) == (409, "region_page_outside")


def test_nobody_writes_later_before_the_scans(client: TestClient) -> None:
    class_id: int = create_class(client)
    student: int = add_student(client, class_id, "Muster", "Lena")
    course_id: int = create_course(client, class_id, create_module(client), "2026/27")
    refused: Response = plan(client, create_exam(client, course_id), [student], None)
    assert (refused.status_code, refused.json()["code"]) == (409, "late_exam_not_possible")
