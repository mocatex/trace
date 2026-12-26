"""The Students step: copies matched to students, variants, absences, and copies set aside."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from tests.conftest import ScanSets
from tests.helpers import (
    add_student,
    create_class,
    exam_with_scans_started,
    mask,
    name_box,
    scans_of,
    upload_scans,
)

type Json = Any


class Singles:
    """An exam of a class with 4 students and 3 copies (one PDF per student)."""

    def __init__(
        self, client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
    ) -> None:
        folder, _ = scan_sets("singles")
        self.id: int = exam_with_scans_started(client, students=4)
        pdfs = sorted(folder.glob("*.pdf"))
        assert upload_scans(client, self.id, pdfs, kind="per_student").status_code == 201
        run_jobs()
        self.form: int = client.get(url=f"/api/exams/{self.id}").json()["forms"][0]["id"]
        found: Json = matching_of(client, self.id)
        self.copies: list[int] = [c["id"] for c in found["copies"]]
        self.students: list[int] = [s["id"] for s in found["students"]]


@pytest.fixture
def singles(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> Singles:
    return Singles(client, scan_sets, run_jobs)


def matching_of(client: TestClient, exam_id: int) -> Json:
    response: Response = client.get(url=f"/api/exams/{exam_id}/matching")
    assert response.status_code == 200, response.json()
    return response.json()


def match(client: TestClient, exam_id: int, *pairs: tuple[int, int | None]) -> Response:
    return client.put(
        url=f"/api/exams/{exam_id}/matches",
        json={"matches": [{"copy_id": c, "student_id": s} for c, s in pairs]},
    )


def student_of(found: Json, copy_id: int) -> int | None:
    return next(c["student_id"] for c in found["copies"] if c["id"] == copy_id)


def progress_of(client: TestClient, exam_id: int) -> Json:
    return client.get(url=f"/api/exams/{exam_id}").json()["progress"]


def test_copies_come_in_strip_order_with_the_class_and_no_student_yet(
    client: TestClient, singles: Singles
) -> None:
    found: Json = matching_of(client, singles.id)
    assert [c["number"] for c in found["copies"]] == [1, 2, 3]
    assert [c["id"] for c in found["copies"]] == [
        c["id"] for c in scans_of(client, singles.id)["copies"]
    ]
    assert {c["student_id"] for c in found["copies"]} == {None}
    assert [len(c["page_ids"]) for c in found["copies"]] == [3, 3, 3]
    assert [s["last_name"] for s in found["students"]] == [f"Muster{n}" for n in range(4)]
    assert not found["name_box"]
    assert {c["name_url"] for c in found["copies"]} == {None}
    assert progress_of(client, singles.id)["copies_without_student"] == 3


def test_the_name_box_is_cut_from_each_copy_for_the_teacher(
    client: TestClient, singles: Singles
) -> None:
    saved = client.put(
        url=f"/api/forms/{singles.form}/regions", json={"regions": [name_box(), mask(y=0.5)]}
    )
    assert saved.status_code == 200, saved.json()
    found: Json = matching_of(client, singles.id)
    assert found["name_box"]
    url = str(found["copies"][0]["name_url"])
    picture: Response = client.get(url=url)
    assert picture.status_code == 200
    assert picture.headers["content-type"] == "image/webp"
    assert "immutable" in picture.headers["cache-control"]
    assert client.get(url=url.split("?")[0]).headers["cache-control"] == "no-store"
    other_copy = str(found["copies"][1]["name_url"])
    assert other_copy.split("?")[0] != url.split("?")[0]


def test_a_student_picked_again_moves_and_a_swap_works_in_one_request(
    client: TestClient, singles: Singles
) -> None:
    first, second, third = singles.copies
    anna, ben = singles.students[:2]
    assert match(client, singles.id, (first, anna)).json() == {"moved": []}

    moved: Response = match(client, singles.id, (second, anna))
    assert moved.json() == {"moved": [{"student_id": anna, "from_copy": first, "to_copy": second}]}
    found: Json = matching_of(client, singles.id)
    assert (student_of(found, first), student_of(found, second)) == (None, anna)
    assert next(s["copy_id"] for s in found["students"] if s["id"] == anna) == second

    assert match(client, singles.id, (first, ben)).status_code == 200
    swapped: Response = match(client, singles.id, (first, anna), (second, ben))
    assert swapped.status_code == 200, swapped.json()
    found = matching_of(client, singles.id)
    assert (student_of(found, first), student_of(found, second)) == (anna, ben)
    assert match(client, singles.id, (third, None)).json() == {"moved": []}  # nothing changes
    assert progress_of(client, singles.id)["copies_without_student"] == 1


def test_only_students_of_the_exams_class_and_its_copies(
    client: TestClient, singles: Singles
) -> None:
    stranger: int = add_student(client, create_class(client, name="INF23b"), "Vogel", "Marco")
    refused: Response = match(client, singles.id, (singles.copies[0], stranger))
    assert refused.status_code == 409
    assert refused.json()["code"] == "student_not_in_class"
    assert match(client, singles.id, (999, singles.students[0])).status_code == 404
    assert matching_of(client, singles.id)["copies"][0]["student_id"] is None  # all or nothing


def test_absent_students_and_students_with_exam_data_cant_be_deleted(
    client: TestClient, singles: Singles
) -> None:
    anna, ben = singles.students[:2]
    absent: str = f"/api/exams/{singles.id}/absences"
    assert client.put(url=f"{absent}/{anna}", json={"absent": True}).status_code == 204
    assert next(s for s in matching_of(client, singles.id)["students"] if s["id"] == anna)["absent"]

    assert match(client, singles.id, (singles.copies[0], ben)).status_code == 200
    has_copy: Response = client.put(url=f"{absent}/{ben}", json={"absent": True})
    assert has_copy.json()["code"] == "student_has_copy"
    for student in (anna, ben):  # absent, or with a copy: exam data
        removed: Response = client.post(url="/api/students/remove", json={"ids": [student]})
        assert removed.json()["code"] == "student_has_exam_data"

    assert match(client, singles.id, (singles.copies[1], anna)).status_code == 200
    students: Json = matching_of(client, singles.id)["students"]
    assert not next(s for s in students if s["id"] == anna)["absent"]  # her copy came in


def test_a_copy_set_aside_comes_back_with_its_student(client: TestClient, singles: Singles) -> None:
    copy, anna = singles.copies[1], singles.students[0]
    assert match(client, singles.id, (copy, anna)).status_code == 200
    gone: Response = client.post(url=f"/api/copies/{copy}/set-aside")
    assert gone.status_code == 200, gone.json()
    assert gone.json()["student_id"] == anna
    assert len(matching_of(client, singles.id)["copies"]) == 2
    assert sum(p["set_aside"] for p in scans_of(client, singles.id)["pages"]) == 3

    back: Response = client.post(url=f"/api/exams/{singles.id}/copies", json=gone.json())
    assert back.status_code == 201, back.json()
    found: Json = matching_of(client, singles.id)
    assert [c["number"] for c in found["copies"] if c["student_id"] == anna] == [2]
    again: Response = client.post(url=f"/api/exams/{singles.id}/copies", json=gone.json())
    assert again.json()["code"] == "pages_not_set_aside"


def test_a_copy_of_a_mixed_stack_gets_its_variant_here(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, _ = scan_sets("variants")
    exam_id: int = exam_with_scans_started(client, students=8, variants=True)
    assert upload_scans(client, exam_id, [folder / "variant-A.pdf"]).status_code == 201  # mixed
    run_jobs()
    forms: list[int] = [f["id"] for f in client.get(url=f"/api/exams/{exam_id}").json()["forms"]]
    copy = int(matching_of(client, exam_id)["copies"][0]["id"])
    assert progress_of(client, exam_id)["copies_without_variant"] == 4
    assert client.get(url=f"/api/copies/{copy}/answer-sheets").json() == []

    variant: str = f"/api/copies/{copy}/variant"
    assert client.put(url=variant, json={"form_id": forms[0]}).status_code == 204
    assert len(client.get(url=f"/api/copies/{copy}/answer-sheets").json()) == 1
    assert progress_of(client, exam_id)["copies_without_variant"] == 3

    own: Response = client.put(url=f"/api/copies/{copy}/regions", json={"regions": [mask()]})
    assert own.status_code == 200, own.json()
    refused: Response = client.put(url=variant, json={"form_id": forms[1]})
    assert refused.json()["code"] == "copy_has_own_regions"
    changed: Response = client.put(url=variant, json={"form_id": forms[1], "drop_regions": True})
    assert changed.status_code == 204
    assert matching_of(client, exam_id)["copies"][0]["own_regions"] == 0
    assert client.put(url=variant, json={"form_id": 999}).status_code == 404
