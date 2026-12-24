"""Arranging the page strip by hand (M3 step 5): turn, cut, join, move, set aside, bring back,
undo; and the pages TRACE turned."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import ScanSets
from tests.helpers import exam_with_scans_started, scans_of, upload_scans
from trace_app.db.models.audit import AuditEvent
from trace_app.domain.strip import Strip, StripPage
from trace_app.services import scans

type Json = dict[str, Any]


def strip_of(scans: Json) -> Json:
    """The strip as the Scans step would send it unchanged."""
    index: dict[int, int] = {
        page_id: number
        for number, copy in enumerate(scans["copies"])
        for page_id in copy["page_ids"]
    }
    return {
        "copies": [{"id": copy["id"]} for copy in scans["copies"]],
        "pages": [
            {"id": page["id"], "rotation": page["rotation"], "copy_index": index.get(page["id"])}
            for page in scans["pages"]
        ],
    }


def arrange(client: TestClient, exam_id: int, strip: Json) -> Response:
    return client.put(url=f"/api/exams/{exam_id}/strip", json=strip)


@pytest.fixture
def clean(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> int:
    """An exam with the clean stack: 11 copies of 3 pages, split at every page 1."""
    folder, _ = scan_sets("clean")
    exam_id: int = exam_with_scans_started(client)
    assert upload_scans(client, exam_id, [folder / "clean.pdf"]).status_code == 201
    run_jobs()
    return exam_id


def audit_payloads(sessions: sessionmaker[Session], action: str) -> list[Any]:
    with sessions() as session:
        return list(
            session.scalars(
                statement=select(AuditEvent.payload)
                .where(AuditEvent.action == action)
                .order_by(AuditEvent.id)
            )
        )


def test_the_strip_as_shown_changes_nothing(
    client: TestClient, clean: int, sessions: sessionmaker[Session]
) -> None:
    before: Json = scans_of(client, clean)

    response: Response = arrange(client, clean, strip_of(before))

    assert response.status_code == 200
    assert response.json() == before
    assert audit_payloads(sessions, "strip_arranged") == []


def test_cutting_a_copy_makes_a_new_one_and_undo_joins_them_again(
    client: TestClient, clean: int, sessions: sessionmaker[Session]
) -> None:
    before: Json = scans_of(client, clean)
    first: Json = before["copies"][0]
    cut: Json = strip_of(before)
    cut["copies"].insert(1, {"id": None})  # a new copy after the first
    for page in cut["pages"]:
        if page["copy_index"] is not None and page["copy_index"] >= 1:
            page["copy_index"] += 1
        if page["id"] in first["page_ids"][1:]:
            page["copy_index"] = 1

    after: Json = arrange(client, clean, cut).json()

    assert [copy["page_ids"] for copy in after["copies"][:2]] == [
        first["page_ids"][:1],
        first["page_ids"][1:],
    ]
    assert after["copies"][0]["id"] == first["id"]  # the copy itself stays
    assert after["copies"][1]["form_id"] == first["form_id"]  # the new one keeps its variant
    assert len(after["copies"]) == 12
    assert after["uploads"][0]["arranged_by_hand"] is True
    assert [w["code"] for w in after["warnings"]] == ["copy_page_count", "more_copies"]
    assert audit_payloads(sessions, "strip_arranged") == [
        {
            "copies": {"from": 11, "to": 12},
            "pages_changed": 3,
            "turned": 0,
            "set_aside": 0,
            "brought_back": 0,
        }
    ]

    undone: Json = arrange(client, clean, strip_of(before)).json()  # what Undo sends

    assert undone["copies"] == before["copies"]
    assert undone["warnings"] == []


def test_undo_after_joining_brings_the_deleted_copy_back_as_a_new_one(
    client: TestClient, clean: int
) -> None:
    before: Json = scans_of(client, clean)
    joined: Json = strip_of(before)
    for page in joined["pages"]:
        if page["copy_index"] is not None and page["copy_index"] >= 1:
            page["copy_index"] -= 1  # copy 2 joins copy 1, the others move up
    joined["copies"].pop(1)
    after: Json = arrange(client, clean, joined).json()
    assert len(after["copies"]) == 10

    undone: Response = arrange(client, clean, strip_of(before))  # names the deleted copy

    assert undone.status_code == 200
    copies: list[Json] = undone.json()["copies"]
    assert [c["page_ids"] for c in copies] == [c["page_ids"] for c in before["copies"]]
    assert copies[1]["id"] not in {c["id"] for c in before["copies"]}  # a new id
    assert copies[1]["form_id"] == before["copies"][1]["form_id"]


def test_turning_a_page_turned_by_trace_takes_its_hint_away(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, _ = scan_sets("messy")
    exam_id: int = exam_with_scans_started(client)
    upload_scans(client, exam_id, [folder / "messy.pdf"])
    run_jobs()
    before: Json = scans_of(client, exam_id)
    turned_by_trace: list[int] = [p["id"] for p in before["pages"] if p["auto_rotated"]]
    strip: Json = strip_of(before)
    for page in strip["pages"]:
        if page["id"] == turned_by_trace[0]:
            page["rotation"] = 0  # TRACE was wrong, say

    after: Json = arrange(client, exam_id, strip).json()

    page: Json = next(p for p in after["pages"] if p["id"] == turned_by_trace[0])
    assert (page["rotation"], page["auto_rotated"]) == (0, False)
    assert after["uploads"][0]["arranged_by_hand"] is False  # no copy changed
    assert after["copies"] == before["copies"]

    checked: Response = client.post(url=f"/api/exams/{exam_id}/turned-pages-checked")

    assert checked.status_code == 200
    assert not any(p["auto_rotated"] for p in checked.json()["pages"])
    assert [p["rotation"] for p in checked.json()["pages"]] == [
        p["rotation"] for p in after["pages"]
    ]  # only the hint goes


def test_a_page_set_aside_is_kept_and_can_come_back(client: TestClient, clean: int) -> None:
    before: Json = scans_of(client, clean)
    last = int(before["copies"][0]["page_ids"][-1])
    strip: Json = strip_of(before)
    for page in strip["pages"]:
        if page["id"] == last:
            page["copy_index"] = None

    after: Json = arrange(client, clean, strip).json()

    page: Json = next(p for p in after["pages"] if p["id"] == last)
    assert (page["set_aside"], page["copy_id"]) == (True, None)
    assert [p["id"] for p in after["pages"]] == [p["id"] for p in before["pages"]]  # in place
    assert after["warnings"][0] == {
        "code": "copy_page_count",
        "ids": [before["copies"][0]["id"]],
        "count": 0,
    }

    back: Json = arrange(client, clean, strip_of(before)).json()

    assert back["copies"] == before["copies"]
    assert not any(p["set_aside"] for p in back["pages"])


def test_pages_move_within_and_between_copies(client: TestClient, clean: int) -> None:
    before: Json = scans_of(client, clean)
    first, second = before["copies"][0]["page_ids"], before["copies"][1]["page_ids"]
    order: list[int] = [p["id"] for p in before["pages"]]
    # Copy 1 gets its pages 1, 3, 2, then the first page of copy 2 (e.g. a loose extra sheet).
    moved: list[int] = [first[0], first[2], first[1], second[0], *second[1:], *order[6:]]
    strip: Json = strip_of(before)
    by_id: dict[int, Json] = {page["id"]: page for page in strip["pages"]}
    by_id[second[0]]["copy_index"] = 0
    strip["pages"] = [by_id[page_id] for page_id in moved]

    after: Json = arrange(client, clean, strip).json()

    assert [p["id"] for p in after["pages"]] == moved
    assert after["copies"][0]["page_ids"] == [first[0], first[2], first[1], second[0]]
    assert after["copies"][1]["page_ids"] == second[1:]


def test_the_scans_show_a_copys_pages_in_their_new_order_in_the_same_session(
    client: TestClient, clean: int, sessions: sessionmaker[Session]
) -> None:
    before: Json = scans_of(client, clean)
    first: list[int] = [int(page_id) for page_id in before["copies"][0]["page_ids"]]
    index: dict[int, int] = {
        page_id: n for n, copy in enumerate(before["copies"]) for page_id in copy["page_ids"]
    }
    order: list[int] = [*reversed(first), *(p["id"] for p in before["pages"][len(first) :])]
    strip = Strip(
        copies=tuple(copy["id"] for copy in before["copies"]),
        pages=tuple(StripPage(id=id_, rotation=0, copy=index[id_]) for id_ in order),
    )
    with sessions() as session:
        loaded = scans.get_scans(session, clean)  # the copies stay loaded, pages in old order

        scans.arrange_strip(session, clean, strip)
        after = scans.get_scans(session, clean)

        assert [page.id for page in after.copies[0].pages] == list(reversed(first))
        assert loaded.copies[0] is after.copies[0]  # the same object, read again


def test_a_strip_with_other_pages_or_broken_copies_is_refused(
    client: TestClient, clean: int
) -> None:
    before: Json = scans_of(client, clean)
    missing: Json = strip_of(before)
    missing["pages"].pop()
    in_two_pieces: Json = strip_of(before)
    in_two_pieces["pages"][1]["copy_index"] = 1  # copy 1, then copy 2, then copy 1 again

    for strip, code in [(missing, "strip_changed"), (in_two_pieces, "strip_invalid")]:
        response: Response = arrange(client, clean, strip)
        assert (response.status_code, response.json()["code"]) == (409, code)
    assert scans_of(client, clean) == before


def test_new_pages_per_copy_leave_a_stack_arranged_by_hand_alone(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, manifest = scan_sets("singles")
    exam_id: int = exam_with_scans_started(client, students=1)
    upload_scans(client, exam_id, [folder / manifest.uploads[0].file])  # 3 pages, by count
    run_jobs()
    before: Json = scans_of(client, exam_id)
    assert before["uploads"][0]["split_method"] == "page_count"
    set_aside: Json = strip_of(before)
    set_aside["pages"][-1]["copy_index"] = None
    arrange(client, exam_id, set_aside)

    after: Json = client.put(
        url=f"/api/exams/{exam_id}/pages-per-copy", json={"pages_per_copy": 1}
    ).json()

    assert [len(copy["page_ids"]) for copy in after["copies"]] == [2]  # not split again
