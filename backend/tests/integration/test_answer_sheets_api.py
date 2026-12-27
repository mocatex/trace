"""Answer sheets (M5 step 3): one per copy and exercise, each with its own pseudonym, and their
pictures cut exactly as the AI gets them."""

import io
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from tests.helpers import (
    arrange,
    exam_with_scans_started,
    exercises_of,
    region,
    save_regions,
    scans_of,
    sheets,
    strip_of,
    upload_scans,
    write_lock_free,
)
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.audit import AuditEvent
from trace_app.domain.pseudonyms import is_pseudonym
from trace_app.domain.regions import Rect, pixel_box
from trace_app.ingestion.crops import MARGIN, cut, upright
from trace_app.services import answer_sheets
from trace_app.storage.data_dir import DataDir

type Json = Any


@pytest.fixture
def clean(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> int:
    """An exam with three exercises and the clean stack: 11 copies of 3 pages."""
    folder, _ = scan_sets("clean")
    exam_id: int = exam_with_scans_started(client, exercises=3)
    assert upload_scans(client, exam_id, [folder / "clean.pdf"]).status_code == 201
    run_jobs()
    return exam_id


def test_every_copy_gets_one_answer_sheet_per_exercise_with_its_own_pseudonym(
    client: TestClient, session: Session, clean: int
) -> None:
    copies: list[Json] = scans_of(client, clean)["copies"]
    exercises: list[int] = exercises_of(client, clean)
    found: list[Json] = [sheet for copy in copies for sheet in sheets(client, copy["id"])]

    assert len(copies) == 11
    assert [sheet["exercise_id"] for sheet in sheets(client, copies[0]["id"])] == exercises
    pseudonyms: list[str] = [sheet["pseudonym"] for sheet in found]
    assert len(set(pseudonyms)) == 33
    assert all(is_pseudonym(p) for p in pseudonyms)
    assert {(s["content_type"], s["is_blank"], len(s["parts"])) for s in found} == {
        ("image", False, 0)  # no regions yet
    }
    payloads: list[Any] = list(
        session.scalars(
            select(AuditEvent.payload).where(AuditEvent.action == "answer_sheets_updated")
        )
    )
    assert payloads == [{"added": 33, "removed": 0}]


def test_a_cut_copy_gets_new_answer_sheets_and_a_joined_one_takes_its_own_along(
    client: TestClient, clean: int
) -> None:
    before: Json = scans_of(client, clean)
    first: Json = before["copies"][0]
    kept: list[str] = [sheet["pseudonym"] for sheet in sheets(client, first["id"])]
    cut_strip: Json = strip_of(before)
    cut_strip["copies"].insert(1, {"id": None})
    for page in cut_strip["pages"]:
        if page["copy_index"] is not None and page["copy_index"] >= 1:
            page["copy_index"] += 1
        if page["id"] in first["page_ids"][1:]:
            page["copy_index"] = 1

    new_copy = int(arrange(client, clean, cut_strip).json()["copies"][1]["id"])

    assert [sheet["pseudonym"] for sheet in sheets(client, first["id"])] == kept
    new: list[str] = [sheet["pseudonym"] for sheet in sheets(client, new_copy)]
    assert len(new) == 3
    assert not set(new) & set(kept)

    arrange(client, clean, strip_of(before))  # joined again

    assert client.get(url=f"/api/copies/{new_copy}/answer-sheets").status_code == 404
    assert [sheet["pseudonym"] for sheet in sheets(client, first["id"])] == kept


def test_a_copy_gets_the_exercises_of_its_variant_once_its_variant_is_known(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    exam_id: int = exam_with_scans_started(client, variants=True, exercises=2)
    exam: Json = client.get(url=f"/api/exams/{exam_id}").json()
    form_b: Json = exam["forms"][1]
    folder, _ = scan_sets("singles")
    for name, form_id in (("Keller_Ben.pdf", None), ("Mueller_Anna.pdf", form_b["id"])):
        uploaded: Response = upload_scans(
            client, exam_id, [folder / name], kind="per_student", form_id=form_id
        )
        assert uploaded.status_code == 201, uploaded.json()
    run_jobs()

    mixed, of_b = scans_of(client, exam_id)["copies"]

    assert sheets(client, mixed["id"]) == []  # its variant is chosen in the Students step (M6)
    assert [sheet["exercise_id"] for sheet in sheets(client, of_b["id"])] == [
        exercise["id"] for exercise in form_b["exercises"]
    ]


def test_deleting_an_upload_takes_its_answer_sheets_along(
    client: TestClient, session: Session, clean: int
) -> None:
    upload_id = int(scans_of(client, clean)["uploads"][0]["id"])
    assert client.post(url="/api/uploads/delete", json={"ids": [upload_id]}).status_code == 204
    session.rollback()  # read afresh
    assert session.scalar(select(func.count()).select_from(AnswerSheet)) == 0


def picture(client: TestClient, sheet_id: int, part: int) -> Image.Image:
    response: Response = client.get(url=f"/api/answer-sheets/{sheet_id}/parts/{part}")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    return Image.open(fp=io.BytesIO(initial_bytes=response.content))


def test_an_answer_is_cut_as_the_ai_gets_it(
    client: TestClient, session: Session, clean: int, data_dir: DataDir
) -> None:
    form_id = int(client.get(url=f"/api/exams/{clean}").json()["forms"][0]["id"])
    one, two, _ = exercises_of(client, clean)
    answer_rect = Rect(x=0.1, y=0.2, width=0.8, height=0.3)
    name_rect = Rect(x=0.1, y=0.12, width=0.5, height=0.1)  # reaches into the answer
    save_regions(
        client,
        form_id,
        [
            region("answer", two, 2, Rect(x=0.1, y=0.1, width=0.8, height=0.5)),
            region("answer", one, 1, answer_rect),
            region("answer", one, 2, Rect(x=0.1, y=0.7, width=0.8, height=0.2)),
            region("mask", None, 1, name_rect),
        ],
    )
    copy: Json = scans_of(client, clean)["copies"][0]
    first, second, third = sheets(client, copy["id"])

    assert [p["page"] for p in first["parts"]] == [1, 2]  # in reading order
    assert [p["page"] for p in second["parts"]] == [2]
    assert third["parts"] == []

    got: Image.Image = picture(client, first["id"], 1)
    assert first["parts"][1]["picture_url"].startswith(
        f"/api/answer-sheets/{first['id']}/parts/2?v="
    )
    page_id = int(copy["page_ids"][0])
    with Image.open(fp=data_dir.page_image(clean, page_id)) as page:
        expected: Image.Image = cut(upright(page, 0), answer_rect, masks=[name_rect])
        box = pixel_box(answer_rect, page.width, page.height, MARGIN)
    assert got.size == (box.width, box.height)
    assert (got.mode, got.size, got.tobytes()) == (expected.mode, expected.size, expected.tobytes())
    assert got.convert(mode="L").getpixel(xy=(box.width // 2, 5)) == 0  # the name: masked

    for missing in ((first["id"], 3), (third["id"], 1)):
        response = client.get(url=f"/api/answer-sheets/{missing[0]}/parts/{missing[1]}")
        assert response.status_code == 404


def test_cutting_lets_others_write_meanwhile(
    client: TestClient, clean: int, data_dir: DataDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A grid loads its pictures side by side: cutting one may not hold the database, or they
    are cut one after the other, and every other request and job waits."""
    lock_free: list[bool] = []
    cut_part: Callable[..., Image.Image | None] = answer_sheets.cut_part

    def checked(*args: Any, **kwargs: Any) -> Image.Image | None:  # noqa: ANN401 -- passed on
        lock_free.append(write_lock_free(data_dir.database))
        return cut_part(*args, **kwargs)

    monkeypatch.setattr(answer_sheets, "cut_part", checked)
    form_id = int(client.get(url=f"/api/exams/{clean}").json()["forms"][0]["id"])
    one: int = exercises_of(client, clean)[0]
    rect = Rect(x=0.1, y=0.2, width=0.8, height=0.3)
    save_regions(client, form_id, [region("answer", one, 1, rect)])
    first: Json = sheets(client, scans_of(client, clean)["copies"][0]["id"])[0]
    picture(client, first["id"], 1)
    assert lock_free == [True]


def test_a_part_on_a_page_the_copy_lacks_is_marked_and_not_cut(
    client: TestClient, clean: int
) -> None:
    form_id = int(client.get(url=f"/api/exams/{clean}").json()["forms"][0]["id"])
    one, _, _ = exercises_of(client, clean)
    save_regions(
        client, form_id, [region("answer", one, 3, Rect(x=0.1, y=0.1, width=0.8, height=0.5))]
    )
    before: Json = scans_of(client, clean)
    first: Json = before["copies"][0]
    short: Json = strip_of(before)  # the first copy's last page set aside: it has 2 pages
    for page in short["pages"]:
        if page["id"] == first["page_ids"][2]:
            page["copy_index"] = None
    assert arrange(client, clean, short).status_code == 200

    sheet: Json = sheets(client, first["id"])[0]

    assert sheet["parts"] == [
        {"page": 3, "on_copy": False, "picture_url": None, "grid_url": None, "frame": None}
    ]
    assert client.get(url=f"/api/answer-sheets/{sheet['id']}/parts/1").status_code == 404


def test_a_turned_page_is_cut_upright(client: TestClient, clean: int, data_dir: DataDir) -> None:
    form_id = int(client.get(url=f"/api/exams/{clean}").json()["forms"][0]["id"])
    one, _, _ = exercises_of(client, clean)
    rect = Rect(x=0.1, y=0.1, width=0.8, height=0.3)
    save_regions(client, form_id, [region("answer", one, 1, rect)])
    before: Json = scans_of(client, clean)
    page_id = int(before["copies"][0]["page_ids"][0])
    turned: Json = strip_of(before)
    for page in turned["pages"]:
        if page["id"] == page_id:
            page["rotation"] = 180
    assert arrange(client, clean, turned).status_code == 200

    sheet: Json = sheets(client, before["copies"][0]["id"])[0]
    got: Image.Image = picture(client, sheet["id"], 1)

    with Image.open(fp=data_dir.page_image(clean, page_id)) as page:
        expected: Image.Image = cut(upright(page, 180), rect)
    assert (got.mode, got.size, got.tobytes()) == (expected.mode, expected.size, expected.tobytes())


def test_a_pictures_address_changes_whenever_the_picture_does(
    client: TestClient, clean: int
) -> None:
    """A browser keeps a picture it showed under the same address: the address must change."""
    form_id = int(client.get(url=f"/api/exams/{clean}").json()["forms"][0]["id"])
    one, two, _ = exercises_of(client, clean)
    copy_id = int(scans_of(client, clean)["copies"][0]["id"])

    def urls() -> list[str]:
        return [s["parts"][0]["picture_url"] for s in sheets(client, copy_id)[:2]]

    answer_one = region("answer", one, 1, Rect(x=0.1, y=0.3, width=0.8, height=0.3))
    answer_two = region("answer", two, 2, Rect(x=0.1, y=0.1, width=0.8, height=0.5))
    save_regions(client, form_id, [answer_one, answer_two])
    first: list[str] = urls()
    moved = answer_one | {"y": 0.35}
    save_regions(client, form_id, [moved, answer_two])
    second: list[str] = urls()
    save_regions(
        client,
        form_id,
        [moved, answer_two, region("mask", None, 1, Rect(x=0.1, y=0.1, width=0.5, height=0.1))],
    )
    third: list[str] = urls()

    assert first[0] != second[0]  # moved
    assert first[1] == second[1]  # unchanged
    assert second[0] != third[0]  # a mask on its page
    assert second[1] == third[1]  # the mask is on another page
