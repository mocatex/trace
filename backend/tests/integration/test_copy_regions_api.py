"""A copy's own regions and the outlier check (M5 step 4): a template region moved for one
copy, an extra region on an extra sheet, and every copy's answer to an exercise with what is
sure to be wrong with it."""

import io
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from tests.helpers import (
    answer,
    arrange,
    exam_with_scans_started,
    mask,
    name_box,
    scans_of,
    strip_of,
    upload_scans,
)
from tests.integration.test_regions_api import Exam
from trace_app.db.models.audit import AuditEvent
from trace_app.ingestion.crops import MARGIN

type Json = Any


class Messy:
    """An exam with three exercises and the messy stack (10 copies of 3 pages, one with an
    extra sheet), its template drawn: one answer per page and the name masked."""

    def __init__(
        self, client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
    ) -> None:
        folder, _ = scan_sets("messy")
        self.id: int = exam_with_scans_started(client, exercises=3)
        assert upload_scans(client, self.id, [folder / "messy.pdf"]).status_code == 201
        run_jobs()
        exam: Json = client.get(url=f"/api/exams/{self.id}").json()
        self.form: int = exam["forms"][0]["id"]
        self.exercises: list[int] = [e["id"] for e in exam["forms"][0]["exercises"]]
        saved: Response = client.put(
            url=f"/api/forms/{self.form}/regions",
            json={
                "regions": [
                    mask(),
                    *(answer(e, page=n) for n, e in enumerate(self.exercises, start=1)),
                ]
            },
        )
        assert saved.status_code == 200, saved.json()
        self.template: list[Json] = saved.json()["regions"]
        self.copies: list[Json] = scans_of(client, self.id)["copies"]
        self.extra: Json = next(c for c in self.copies if len(c["page_ids"]) == 4)

    def region_of(self, exercise_id: int) -> Json:
        return next(r for r in self.template if r["exercise_id"] == exercise_id)


@pytest.fixture
def messy(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> Messy:
    return Messy(client, scan_sets, run_jobs)


def save_own(client: TestClient, copy_id: int, regions: list[Json]) -> Response:
    return client.put(url=f"/api/copies/{copy_id}/regions", json={"regions": regions})


def check(client: TestClient, exercise_id: int) -> Json:
    response: Response = client.get(url=f"/api/exercises/{exercise_id}/check")
    assert response.status_code == 200, response.json()
    return response.json()


def answer_of(found: Json, copy_id: int) -> Json:
    return next(a for a in found["answers"] if a["copy_id"] == copy_id)


def test_a_copy_moves_a_template_region_for_itself_and_adds_one_on_its_extra_sheet(
    client: TestClient, session: Session, messy: Messy
) -> None:
    third: int = messy.exercises[2]
    copy_id = int(messy.extra["id"])
    before: Json = check(client, third)
    assert before["extra_pages"] == [{"copy_id": copy_id, "pages": [4]}]
    assert len(before["answers"]) == 10
    assert not any(a["own_regions"] or a["page_missing"] for a in before["answers"])

    template: Json = messy.region_of(third)
    moved: Json = answer(third, page=3, y=0.35, replaces_id=template["id"])
    saved: Response = save_own(client, copy_id, [moved, answer(third, page=4, y=0.1)])
    assert saved.status_code == 200, saved.json()

    own: list[Json] = [r for r in saved.json()["regions"] if r["submission_id"] == copy_id]
    assert [(r["page"], r["replaces_id"], r["y"]) for r in own] == [
        (3, template["id"], 0.35),
        (4, None, 0.1),
    ]
    after: Json = check(client, third)
    assert after["extra_pages"] == []
    mine: Json = answer_of(after, copy_id)
    assert mine["own_regions"]
    assert [p["page"] for p in mine["parts"]] == [3, 4]
    others: list[Json] = [a for a in after["answers"] if a["copy_id"] != copy_id]
    assert not any(a["own_regions"] for a in others)
    assert not answer_of(check(client, messy.exercises[0]), copy_id)["own_regions"]

    back: Response = save_own(client, copy_id, [])  # back to the template
    assert [r for r in back.json()["regions"] if r["submission_id"] is not None] == []
    payloads: list[Any] = list(
        session.scalars(select(AuditEvent.payload).where(AuditEvent.action == "copy_regions_saved"))
    )
    assert payloads == [
        {"copy_id": copy_id, "added": 2, "changed": 0, "deleted": 0},
        {"copy_id": copy_id, "added": 0, "changed": 0, "deleted": 2},
    ]


def test_a_copys_mask_on_its_page_counts_as_its_own_region_for_that_answer(
    client: TestClient, messy: Messy
) -> None:
    copy_id = int(messy.copies[0]["id"])
    assert save_own(client, copy_id, [mask(page=2, y=0.9)]).status_code == 200

    assert answer_of(check(client, messy.exercises[1]), copy_id)["own_regions"]  # on page 2
    assert not answer_of(check(client, messy.exercises[0]), copy_id)["own_regions"]


def test_a_copy_can_move_its_name_box_but_never_has_two(client: TestClient, messy: Messy) -> None:
    template: Response = client.put(
        url=f"/api/forms/{messy.form}/regions",
        json={"regions": [{**r, "id": r["id"]} for r in messy.template] + [name_box(y=0.03)]},
    )
    assert template.status_code == 200, template.json()
    name: Json = next(r for r in template.json()["regions"] if r["kind"] == "name")
    copy_id = int(messy.copies[0]["id"])

    extra: Response = save_own(client, copy_id, [name_box(y=0.5)])  # beside the template's
    assert extra.status_code == 409
    assert extra.json()["code"] == "name_box_twice"
    moved: Response = save_own(client, copy_id, [name_box(y=0.06, replaces_id=name["id"])])
    assert moved.status_code == 200, moved.json()
    twice: Response = save_own(
        client, copy_id, [name_box(y=0.06, replaces_id=name["id"]), name_box(y=0.5)]
    )
    assert twice.json()["code"] == "name_box_twice"
    as_mask: Response = save_own(client, copy_id, [mask(replaces_id=name["id"])])
    assert as_mask.json()["code"] == "region_replacement_differs"  # a name box stays one


def test_a_replacement_keeps_its_exercise(client: TestClient, messy: Messy) -> None:
    template: Json = messy.region_of(messy.exercises[0])
    copy_id = int(messy.copies[0]["id"])
    other: Response = save_own(
        client, copy_id, [answer(messy.exercises[1], replaces_id=template["id"])]
    )
    as_mask: Response = save_own(client, copy_id, [mask(replaces_id=template["id"])])

    for refused in (other, as_mask):
        assert refused.status_code == 409
        assert refused.json()["code"] == "region_replacement_differs"
        assert refused.json()["ids"] == [template["id"]]


def test_a_copys_region_lies_on_one_of_its_own_pages(client: TestClient, messy: Messy) -> None:
    three_pages = int(messy.copies[0]["id"])
    refused: Response = save_own(client, three_pages, [answer(messy.exercises[2], page=4)])

    assert refused.status_code == 409
    assert refused.json()["code"] == "region_page_outside"
    assert refused.json()["ids"] == [4]


def test_stale_or_doubled_regions_are_a_conflict(client: TestClient, messy: Messy) -> None:
    copy_id = int(messy.copies[0]["id"])
    template: Json = messy.region_of(messy.exercises[0])
    (own,) = [
        r
        for r in save_own(client, copy_id, [answer(messy.exercises[0], y=0.5)]).json()["regions"]
        if r["submission_id"] == copy_id
    ]
    twice: Json = answer(messy.exercises[0], replaces_id=template["id"])

    for regions, ids in [
        ([answer(messy.exercises[0], id=own["id"] + 1000)], [own["id"] + 1000]),  # unknown
        ([answer(messy.exercises[0], replaces_id=own["id"])], [own["id"]]),  # not a template's
        ([twice, twice], [template["id"]]),  # replaced twice
    ]:
        refused: Response = save_own(client, copy_id, regions)
        assert refused.status_code == 409
        assert (refused.json()["code"], refused.json()["ids"]) == ("regions_changed", ids)


def test_a_template_save_never_touches_a_copys_own_regions(
    client: TestClient, messy: Messy
) -> None:
    copy_id = int(messy.copies[0]["id"])
    saved: Json = save_own(client, copy_id, [mask(page=2)]).json()["regions"]
    (own,) = [r for r in saved if r["submission_id"] == copy_id]

    sent_as_template: Response = client.put(
        url=f"/api/forms/{messy.form}/regions", json={"regions": [*messy.template, own]}
    )

    assert sent_as_template.status_code == 409
    assert sent_as_template.json()["code"] == "regions_changed"


def test_a_copy_of_unknown_variant_has_no_regions_of_its_own(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    exam = Exam(client, scan_sets, variants=True)  # one copy, its variant not chosen
    run_jobs()
    copy_id = int(scans_of(client, exam.id)["copies"][0]["id"])

    refused: Response = save_own(client, copy_id, [mask()])

    assert refused.status_code == 409
    assert refused.json()["code"] == "copy_variant_unknown"
    assert save_own(client, 9999, []).status_code == 404
    assert check(client, exam.exercises[0][0])["answers"] == []  # not in any form's check
    assert client.get(url="/api/exercises/9999/check").status_code == 404


def test_the_check_marks_a_page_the_copy_lacks(client: TestClient, messy: Messy) -> None:
    first: Json = messy.copies[0]
    strip: Json = strip_of(scans_of(client, messy.id))
    for page in strip["pages"]:
        if page["id"] == first["page_ids"][2]:
            page["copy_index"] = None  # set aside: the copy has 2 pages now
    assert arrange(client, messy.id, strip).status_code == 200

    found: Json = answer_of(check(client, messy.exercises[2]), int(first["id"]))

    assert found["page_missing"]
    assert found["parts"] == [
        {"page": 3, "on_copy": False, "picture_url": None, "grid_url": None, "frame": None}
    ]
    assert not answer_of(check(client, messy.exercises[0]), int(first["id"]))["page_missing"]


def test_grid_pictures_are_small_and_kept_while_they_dont_change(
    client: TestClient, messy: Messy
) -> None:
    part: Json = answer_of(check(client, messy.exercises[0]), int(messy.copies[0]["id"]))["parts"][
        0
    ]
    full: Response = client.get(url=part["picture_url"])
    grid: Response = client.get(url=part["grid_url"])
    unversioned: Response = client.get(url=part["grid_url"].replace("v=", "v=old"))

    assert grid.headers["content-type"] == "image/webp"
    assert full.headers["content-type"] == "image/png"
    assert "immutable" in grid.headers["cache-control"]
    assert "immutable" in full.headers["cache-control"]
    assert unversioned.headers["cache-control"] == "no-store"
    with Image.open(io.BytesIO(full.content)) as big, Image.open(io.BytesIO(grid.content)) as small:
        assert small.width <= 800
        assert small.width / small.height == pytest.approx(big.width / big.height, rel=0.01)
        # The frame: the region inside the picture, with the margin around it.
        frame: Json = part["frame"]
        assert frame["x"] * big.width == pytest.approx(MARGIN, abs=1)
        assert frame["y"] * big.height == pytest.approx(MARGIN, abs=1)
        assert (1 - frame["x"] - frame["width"]) * big.width == pytest.approx(MARGIN, abs=1)
