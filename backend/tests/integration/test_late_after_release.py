"""A late exam after the release (M12 step 3b, spec §4.7): the exam goes back to the scans for the
late student only. What the others have stays as it is, whatever is tried on it; the late report
comes with a release of its own, with its own deadline."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from tests.helpers import answer, name_box, rubric_for, save_regions, sheets
from tests.integration.test_grading import start, status_of
from tests.integration.test_late_exams import (
    add_variant,
    confirm_rubrics,
    grade_ids,
    late_scan,
    late_students,
    plan,
)
from tests.integration.test_pseudonymization import Ready, missing_of
from tests.integration.test_release import (
    check_everything,
    checked,
    files,
    release,
    review_done,
    send,
)
from tests.integration.test_reports import report, reports_of, set_texts
from tests.integration.test_review_decisions import overview, own
from tests.integration.test_teacher_notes import Recorder, graded, save, work
from trace_app.llm.backend import GraderBackend
from trace_app.storage.data_dir import DataDir

type Json = Any
type Work = Callable[[GraderBackend], None]

__all__: list[str] = ["checked", "graded", "work"]  # fixtures


@pytest.fixture
def released(checked: Ready, client: TestClient) -> Ready:
    """The class's reports are out, the first one is sent."""
    assert release(client, checked.id, "2027-01-15").status_code == 200
    assert send(client, checked.copies[0]).status_code == 200
    return checked


@pytest.fixture
def late_copy(
    released: Ready, client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> int:
    """The absent student wrote the class's version later: their copy is there."""
    assert plan(client, released.id, [released.students[3]], released.form).status_code == 204
    return late_scan(client, released, scan_sets, run_jobs, released.form)


def contents(data_dir: DataDir) -> dict[str, bytes]:
    return {file.name: file.read_bytes() for file in files(data_dir)}


def grade_late(client: TestClient, exam: Ready, copy: int, work: Work) -> Recorder:
    for sheet in sheets(client, copy):
        url: str = f"/api/answer-sheets/{sheet['id']}/blank"
        assert client.put(url=url, json={"blank": False}).status_code == 200
    assert exam.confirm().status_code == 200
    assert start(client, exam.id).status_code == 201
    grader = Recorder()
    work(grader)
    return grader


def test_only_the_late_copy_is_graded_checked_and_released(
    released: Ready,
    late_copy: int,
    client: TestClient,
    work: Work,
    data_dir: DataDir,
    session: Session,
) -> None:
    grades: list[int] = grade_ids(session)
    before: dict[str, bytes] = contents(data_dir)
    items: Json = overview(client, released.id)["items"]
    grader: Recorder = grade_late(client, released, late_copy, work)

    assert len(grader.requests) == 2  # no comparison with the class either
    assert grade_ids(session)[: len(grades)] == grades
    assert status_of(client, released.id) == "review"
    found: Json = overview(client, released.id)["items"]
    assert [i for i in found if i["copy_id"] != late_copy] == items
    late: list[Json] = [i for i in found if i["copy_id"] == late_copy]
    assert [i["state"] for i in late] == ["open"] * 2
    assert not review_done(client, released.id)

    # Meanwhile the class's reports can be sent, and the late one looked at.
    assert send(client, released.copies[1]).status_code == 200
    assert 'class="preview"' in report(client, late_copy)
    assert 'class="preview"' not in report(client, released.copies[0])
    assert release(client, released.id).json()["code"] == "review_not_done"

    check_everything(client, released.id)
    after: Json = release(client, released.id, "2027-02-01").json()
    assert [(r["number"], r["deadline"]) for r in after["releases"]] == [
        (1, "2027-01-15"),
        (2, "2027-02-01"),
    ]
    of: dict[int, Json] = {c["copy_id"]: c["report"] for c in after["copies"]}
    assert of[late_copy]["release"] == 2
    assert '"deadline": "2027-02-01"' in report(client, late_copy)
    now: dict[str, bytes] = contents(data_dir)
    assert {name: now[name] for name in before} == before
    assert len(now) == len(before) + 1
    assert status_of(client, released.id) == "released"

    # A slip: only the late release is taken back, the class keeps its reports.
    url: str = f"/api/exams/{released.id}/release"
    assert [r["number"] for r in client.delete(url=url).json()["releases"]] == [1]
    assert contents(data_dir) == before
    assert release(client, released.id).json()["releases"][1]["number"] == 2


def test_nothing_of_a_released_copy_can_change(
    released: Ready, late_copy: int, client: TestClient, graded: list[Json], work: Work
) -> None:
    copy: int = released.copies[1]
    exam: str = f"/api/exams/{released.id}"
    sheet: int = int(next(r["sheet_id"] for r in graded if r["copy_id"] == copy))
    first, second = released.exercises
    details: Json = client.get(url=exam).json()
    uploads: Json = client.get(url=f"{exam}/scans").json()["uploads"]
    settings: Json = {
        key: details[key]
        for key in ("title", "exam_date", "language", "exam_code", "settings", "grade_scale")
    }
    template: list[Json] = [answer(first, page=1), answer(second, page=2), name_box()]
    refused: dict[str, Response] = {
        "student": client.put(
            url=f"{exam}/matches", json={"matches": [{"copy_id": copy, "student_id": None}]}
        ),
        "student of another": client.put(
            url=f"{exam}/matches",
            json={"matches": [{"copy_id": late_copy, "student_id": released.students[1]}]},
        ),
        "set aside": client.post(url=f"/api/copies/{copy}/set-aside", json={"delete_grades": True}),
        "upload": client.post(
            url="/api/uploads/delete", json={"ids": [uploads[0]["id"]], "delete_grades": True}
        ),
        "own regions": client.put(url=f"/api/copies/{copy}/regions", json={"regions": []}),
        "regions": client.put(
            url=f"/api/forms/{released.form}/regions", json={"regions": template}
        ),
        "blank": client.put(url=f"/api/answer-sheets/{sheet}/blank", json={"blank": True}),
        "rubric": client.put(url=f"/api/exercises/{first}/rubric-draft", json=rubric_for(points=4)),
        "settings": client.put(url=exam, json={**settings, "is_evaluation": False}),
    }
    codes = {"copies_released", "form_released", "exam_released"}
    found: dict[str, Json] = {what: r.json().get("code") for what, r in refused.items()}
    assert {what: code for what, code in found.items() if code not in codes} == {}

    grade_late(client, released, late_copy, work)
    late: dict[str, Response] = {
        "own points": own(client, sheet),
        "note": save(client, sheet, "A note"),
        "grade again": client.post(url=f"/api/answer-sheets/{sheet}/regrade"),
        "approval": client.post(
            url=f"{exam}/review/take-back",
            json={
                "grade_ids": [
                    i["grade_id"]
                    for i in overview(client, released.id)["items"]
                    if i["copy_id"] != late_copy
                ]
            },
        ),
        "texts": set_texts(client, released.id, "Hi", ""),
    }
    found = {what: r.json().get("code") for what, r in late.items()}
    assert {what: code for what, code in found.items() if code not in codes} == {}
    # Full points for everyone means everyone whose result is still open.
    results: Json = client.get(url=f"/api/exercises/{first}/results").json()["answers"]
    assert {r["copy_id"] for r in results if not r["released"]} == {late_copy}


def test_a_late_variant_after_the_release(
    released: Ready,
    client: TestClient,
    work: Work,
    scan_sets: ScanSets,
    run_jobs: Callable[[], None],
) -> None:
    assert [s["id"] for s in late_students(client, released.id)] == [released.students[3]]
    form: Json = add_variant(client, released)["forms"][1]
    assert form["in_preparation"] is True
    assert status_of(client, released.id) == "released"  # nothing starts before the scan is there
    confirm_rubrics(client, form)
    copy: int = late_scan(client, released, scan_sets, run_jobs, form["id"])
    forms: Json = client.get(url=f"/api/exams/{released.id}").json()["forms"]
    assert [f["released"] for f in forms] == [True, False]
    first, second = (e["id"] for e in form["exercises"])
    save_regions(client, form["id"], [answer(first, page=1), answer(second, page=2), name_box()])
    grade_late(client, released, copy, work)
    check_everything(client, released.id)
    assert len(release(client, released.id).json()["releases"]) == 2


def test_the_late_exam_does_not_take_place_after_all(
    released: Ready, late_copy: int, client: TestClient, graded: list[Json]
) -> None:
    back: str = f"/api/exams/{released.id}/back-to-released"
    refused: Response = client.post(url=back)
    assert (refused.json()["code"], refused.json()["ids"]) == ("late_scans_there", [late_copy])
    uploads: Json = client.get(url=f"/api/exams/{released.id}/scans").json()["uploads"]
    newest: int = max(u["id"] for u in uploads)
    deleted: Response = client.post(url="/api/uploads/delete", json={"ids": [newest]})
    assert deleted.status_code == 204, deleted.text
    absent: str = f"/api/exams/{released.id}/absences/{released.students[3]}"
    client.put(url=absent, json={"absent": True})
    assert missing_of(released.confirm()) == ["no_new_copies"]  # nothing to grade
    assert client.post(url=back).json()["status"] == "released"
    assert len(reports_of(client, released.id)["releases"]) == 1


def test_only_a_released_exam_goes_back_to_released(exam: Ready, client: TestClient) -> None:
    url: str = f"/api/exams/{exam.id}/back-to-released"
    assert client.post(url=url).json()["code"] == "exam_not_released"


def test_the_release_is_not_taken_back_while_a_late_exam_is_on_its_way(
    released: Ready, late_copy: int, client: TestClient, work: Work, data_dir: DataDir
) -> None:
    """Also with no report sent: it would take the class's results along."""
    assert send(client, released.copies[0], sent=False).status_code == 200
    before: dict[str, bytes] = contents(data_dir)
    url: str = f"/api/exams/{released.id}/release"
    assert client.delete(url=url).json()["code"] == "exam_not_released"  # at the scans
    for sheet in sheets(client, late_copy):
        client.put(url=f"/api/answer-sheets/{sheet['id']}/blank", json={"blank": False})
    assert released.confirm().status_code == 200
    assert status_of(client, released.id) == "grading"
    assert client.delete(url=url).json()["code"] == "exam_not_released"
    assert start(client, released.id).status_code == 201
    work(Recorder())
    assert status_of(client, released.id) == "review"
    assert client.delete(url=url).json()["code"] == "exam_not_released"  # in the review
    assert contents(data_dir) == before
