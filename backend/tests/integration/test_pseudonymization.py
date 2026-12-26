"""Confirming the pseudonymization (M6 step 5): what it needs, what it locks, going back, the
samples as the AI gets them, and the warnings about answers that can't be cut as drawn."""

import json
import re
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from tests.conftest import ScanSets
from tests.helpers import (
    answer,
    arrange,
    create_class,
    create_course,
    create_exam,
    create_module,
    exam_with_scans_started,
    name_box,
    rubric_for,
    save_regions,
    scans_of,
    sheets,
    strip_of,
    upload_scans,
)
from tests.integration.test_copy_regions_api import Messy

type Json = Any


class Ready:
    """An exam with two exercises of 4 points, for a class of 4 students; 3 of them wrote it
    (one PDF each). `match`, `draw`, `confirm_rubrics` and `absent` make it ready."""

    def __init__(
        self, client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
    ) -> None:
        self.client: TestClient = client
        folder, _ = scan_sets("singles")
        self.id: int = exam_with_scans_started(client, students=4, exercises=2)
        pdfs = sorted(folder.glob("*.pdf"))
        assert upload_scans(client, self.id, pdfs, kind="per_student").status_code == 201
        run_jobs()
        exam: Json = client.get(url=f"/api/exams/{self.id}").json()
        self.form: int = exam["forms"][0]["id"]
        self.exercises: list[int] = [e["id"] for e in exam["forms"][0]["exercises"]]
        found: Json = client.get(url=f"/api/exams/{self.id}/matching").json()
        self.copies: list[int] = [c["id"] for c in found["copies"]]
        self.students: list[int] = [s["id"] for s in found["students"]]

    def match(self) -> Response:
        pairs = zip(self.copies, self.students, strict=False)
        return self.client.put(
            url=f"/api/exams/{self.id}/matches",
            json={"matches": [{"copy_id": c, "student_id": s} for c, s in pairs]},
        )

    def absent(self) -> Response:
        """The student without a copy."""
        return self.client.put(
            url=f"/api/exams/{self.id}/absences/{self.students[3]}", json={"absent": True}
        )

    def draw(self) -> None:
        first, second = self.exercises
        save_regions(
            self.client, self.form, [answer(first, page=1), answer(second, page=2), name_box()]
        )

    def confirm_rubrics(self) -> None:
        for exercise in self.exercises:
            url: str = f"/api/exercises/{exercise}/rubric-draft"
            assert self.client.put(url=url, json=rubric_for(points=4)).status_code == 200
            assert self.client.post(url=f"{url}/confirm").status_code == 200

    def make_ready(self) -> None:
        assert self.match().status_code == 200
        assert self.absent().status_code == 204
        self.draw()
        self.confirm_rubrics()

    def confirm(self) -> Response:
        return self.client.post(url=f"/api/exams/{self.id}/confirm-pseudonymization")


@pytest.fixture
def ready(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> Ready:
    return Ready(client, scan_sets, run_jobs)


@pytest.fixture
def messy(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> Messy:
    return Messy(client, scan_sets, run_jobs)


def missing_of(refused: Response) -> list[str]:
    """What a refused confirmation says is missing."""
    assert refused.status_code == 409, refused.json()
    assert refused.json()["code"] == "not_ready"
    return str(refused.json()["detail"]).split(": ", 1)[1].split(", ")


def test_confirming_needs_everything_ready_and_says_what_is_missing(ready: Ready) -> None:
    assert missing_of(ready.confirm()) == [
        "copies_without_student",
        "students_missing",
        "name_box_missing",
        "regions_missing",
        "rubrics_open",
    ]
    assert ready.match().status_code == 200
    ready.draw()
    assert missing_of(ready.confirm()) == ["students_missing", "rubrics_open"]
    assert ready.absent().status_code == 204  # accounted for: absent
    ready.confirm_rubrics()

    confirmed: Response = ready.confirm()

    assert confirmed.status_code == 200, confirmed.json()
    assert confirmed.json()["status"] == "grading"
    assert confirmed.json()["progress"]["absent"] == 1


def test_only_an_exam_in_its_scans_phase_can_be_confirmed(client: TestClient) -> None:
    course_id: int = create_course(client, create_class(client), create_module(client), "2026/27")
    exam_id: int = create_exam(client, course_id)

    refused: Response = client.post(url=f"/api/exams/{exam_id}/confirm-pseudonymization")

    assert (refused.status_code, refused.json()["code"]) == (409, "exam_status_change")
    assert client.post(url="/api/exams/9999/confirm-pseudonymization").status_code == 404


def test_confirming_locks_the_scans_and_going_back_opens_them_again(ready: Ready) -> None:
    client: TestClient = ready.client
    ready.make_ready()
    assert ready.confirm().status_code == 200
    first: int = ready.exercises[0]

    locked: list[Response] = [
        client.put(url=f"/api/forms/{ready.form}/regions", json={"regions": []}),
        ready.match(),
        ready.absent(),
        client.put(url=f"/api/exercises/{first}/rubric-draft", json=rubric_for(points=4)),
        client.put(
            url=f"/api/answer-sheets/{sheets(client, ready.copies[0])[0]['id']}/blank",
            json={"blank": True},
        ),
    ]
    assert [(r.status_code, r.json()["code"]) for r in locked] == [(409, "exam_locked")] * 5

    back: Response = client.post(url=f"/api/exams/{ready.id}/back-to-scans")
    assert back.status_code == 200, back.json()
    assert back.json()["status"] == "ingest"
    assert ready.match().status_code == 200  # open again
    assert ready.confirm().status_code == 200  # still ready: confirmed again

    again: Response = client.post(url=f"/api/exams/{ready.id}/back-to-scans")
    assert again.status_code == 200
    refused: Response = client.post(url=f"/api/exams/{ready.id}/back-to-scans")
    assert (refused.status_code, refused.json()["code"]) == (409, "exam_status_change")


def samples(client: TestClient, exam_id: int, seed: int) -> list[Json]:
    response: Response = client.get(url=f"/api/exams/{exam_id}/samples", params={"seed": seed})
    assert response.status_code == 200, response.json()
    return response.json()


def test_samples_are_one_answer_per_exercise_exactly_as_the_ai_gets_it(ready: Ready) -> None:
    client: TestClient = ready.client
    assert samples(client, ready.id, seed=1) == []  # no regions yet
    ready.make_ready()

    found: list[Json] = samples(client, ready.id, seed=1)

    assert [s["answer"]["exercise_id"] for s in found] == ready.exercises
    assert samples(client, ready.id, seed=1) == found  # the same seed, the same answers
    for sample in found:
        assert sample["copy_id"] in ready.copies
        assert sample["copy_number"] == ready.copies.index(sample["copy_id"]) + 1
        assert re.fullmatch(r"[0-9A-Z]{4}-[0-9A-Z]{4}", sample["answer"]["pseudonym"])
        picture: Response = client.get(url=sample["answer"]["parts"][0]["picture_url"])
        assert (picture.status_code, picture.headers["content-type"]) == (200, "image/png")
    names: Json = client.get(url=f"/api/exams/{ready.id}/matching").json()["students"]
    text: str = json.dumps(found)
    assert not any(s["last_name"] in text or s["first_name"] in text for s in names)
    picked: set[int] = {samples(client, ready.id, seed)[0]["copy_id"] for seed in range(12)}
    assert len(picked) > 1  # other seeds, other answers


def test_samples_prefer_an_answer_that_is_sent(ready: Ready) -> None:
    client: TestClient = ready.client
    ready.draw()
    first: int = ready.exercises[0]
    for copy_id in ready.copies[:2]:
        sheet: Json = next(s for s in sheets(client, copy_id) if s["exercise_id"] == first)
        blank: Response = client.put(
            url=f"/api/answer-sheets/{sheet['id']}/blank", json={"blank": True}
        )
        assert blank.status_code == 200, blank.json()

    picked: set[int] = {samples(client, ready.id, seed)[0]["copy_id"] for seed in range(8)}

    assert picked == {ready.copies[2]}  # the only answer to exercise 1 that isn't blank


def test_cut_problems_warn_about_answers_on_missing_pages_and_uncovered_pages(
    client: TestClient, messy: Messy
) -> None:
    first: Json = messy.copies[0]
    strip: Json = strip_of(scans_of(client, messy.id))
    for page in strip["pages"]:
        if page["id"] == first["page_ids"][2]:
            page["copy_index"] = None  # set aside: the copy has 2 pages now
    assert arrange(client, messy.id, strip).status_code == 200

    response: Response = client.get(url=f"/api/exams/{messy.id}/cut-problems")

    assert response.status_code == 200, response.json()
    extra: int = messy.copies.index(messy.extra) + 1
    assert response.json() == [
        {
            "copy_id": first["id"],
            "copy_number": 1,
            "form_id": messy.form,
            "missing": [{"exercise_id": messy.exercises[2], "page": 3}],
            "extra_pages": [],
        },
        {
            "copy_id": messy.extra["id"],
            "copy_number": extra,
            "form_id": messy.form,
            "missing": [],
            "extra_pages": [4],
        },
    ]


def test_a_variant_nobody_wrote_needs_no_regions(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, _ = scan_sets("variants")
    exam_id: int = exam_with_scans_started(client, students=8, variants=True)
    forms: list[Json] = client.get(url=f"/api/exams/{exam_id}").json()["forms"]
    a: Json = forms[0]
    pdf = folder / "variant-A.pdf"
    assert upload_scans(client, exam_id, [pdf], form_id=a["id"]).status_code == 201
    run_jobs()

    def progress() -> Json:
        return client.get(url=f"/api/exams/{exam_id}").json()["progress"]

    assert (progress()["exercises_without_region"], progress()["forms_without_name_box"]) == (1, 1)
    save_regions(client, a["id"], [answer(a["exercises"][0]["id"]), name_box()])
    assert (progress()["exercises_without_region"], progress()["forms_without_name_box"]) == (0, 0)

    # A mixed stack: any variant may turn up, so every one needs its regions again.
    assert upload_scans(client, exam_id, [pdf]).status_code == 201
    run_jobs()
    assert (progress()["exercises_without_region"], progress()["forms_without_name_box"]) == (1, 1)
