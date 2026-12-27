"""Blank answers (M5 step 5): measured on the messy test stack through the whole pipeline
(upload, render, regions), stored until the pictures change, and the teacher's choice."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, update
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
from trace_app.config import Settings
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam
from trace_app.dev_scans import BLANK, CLASS_EXAM, CopyEntry, layout
from trace_app.ingestion.blank import BLANK_INK
from trace_app.services import blanks
from trace_app.storage.data_dir import DataDir

type Json = Any

GENEROUS: float = 3.0
"""mm drawn around each printed box, as a teacher would: the box's border is inside."""


@pytest.fixture
def messy(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> int:
    """The messy stack (10 copies; exercise 2 left blank once, exercise 3 twice) with
    regions drawn around the answer boxes and masks over name and class."""
    folder, _ = scan_sets("messy")
    exam_id: int = exam_with_scans_started(client, exercises=3)
    assert upload_scans(client, exam_id, [folder / "messy.pdf"]).status_code == 201
    run_jobs()
    save_regions(client, form_of(client, exam_id), template(client, exam_id))
    return exam_id


def form_of(client: TestClient, exam_id: int) -> int:
    return int(client.get(url=f"/api/exams/{exam_id}").json()["forms"][0]["id"])


def template(client: TestClient, exam_id: int, grow: float = GENEROUS) -> list[Json]:
    exercises: list[int] = exercises_of(client, exam_id)
    return [
        region("mask", None, f.page, f.rect(around=1))
        if f.kind in {"name", "class"}
        else region("answer", exercises[int(f.label) - 1], f.page, f.rect(around=grow))
        for f in layout(CLASS_EXAM)
    ]


def check(client: TestClient, exam_id: int, label: str) -> list[Json]:
    """The answers to exercise `label`, in the order of the stack (the manifest's)."""
    exercise: int = exercises_of(client, exam_id)[int(label) - 1]
    response: Response = client.get(url=f"/api/exercises/{exercise}/check")
    assert response.status_code == 200, response.json()
    by_copy: dict[int, Json] = {answer["copy_id"]: answer for answer in response.json()["answers"]}
    return [by_copy[copy["id"]] for copy in scans_of(client, exam_id)["copies"]]


def test_exactly_the_answers_left_empty_are_blank(
    client: TestClient, messy: int, scan_sets: ScanSets
) -> None:
    _, manifest = scan_sets("messy")
    copies: list[CopyEntry] = manifest.uploads[0].copies
    assert sum(copy.answers[label] == BLANK for copy in copies for label in "123") == 3

    for label in ("1", "2", "3"):
        answers: list[Json] = check(client, messy, label)
        empty: list[bool] = [copy.answers[label] == BLANK for copy in copies]

        assert [answer["is_blank"] for answer in answers] == empty, label
        assert not any(answer["blank_by_teacher"] for answer in answers)
        for answer, left_empty in zip(answers, empty, strict=True):
            if left_empty:
                assert answer["ink"] < BLANK_INK / 10
            else:  # also the crossed-out start and the copy fed upside down
                assert answer["ink"] > 10 * BLANK_INK


def test_with_the_task_printed_in_the_region_no_answer_is_ever_blank(
    client: TestClient, messy: int
) -> None:
    whole_pages: list[Json] = [
        r if r["kind"] == "mask" else {**r, "x": 0, "y": 0, "width": 1, "height": 1}
        for r in template(client, messy)
    ]
    save_regions(client, form_of(client, messy), whole_pages)

    answers: list[Json] = [a for label in "123" for a in check(client, messy, label)]

    assert not any(answer["is_blank"] for answer in answers)
    assert min(answer["ink"] for answer in answers) > 20 * BLANK_INK  # the printed task


def test_an_answer_is_measured_once_until_its_picture_changes(
    client: TestClient, messy: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    measure: Callable[..., float] = blanks.written_ink

    def counted(*args: Any, **kwargs: Any) -> float:  # noqa: ANN401 -- passed through
        calls.append(1)
        return measure(*args, **kwargs)

    monkeypatch.setattr(blanks, "written_ink", counted)

    check(client, messy, "1")
    check(client, messy, "1")
    assert len(calls) == 10  # once per copy

    moved: list[Json] = template(client, messy)
    moved[2] = {**moved[2], "y": moved[2]["y"] + 0.001}  # exercise 1's region, a little lower
    save_regions(client, form_of(client, messy), moved)
    check(client, messy, "1")
    check(client, messy, "2")
    assert len(calls) == 30  # exercise 1 again, exercise 2 for the first time


def test_measuring_lets_others_write_meanwhile(
    client: TestClient, messy: int, data_dir: DataDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Measuring a whole exercise takes a second or two: no transaction may hold the database
    meanwhile, or every other request and the jobs wait."""
    lock_free: list[bool] = []
    measure: Callable[..., float] = blanks.written_ink

    def checked(*args: Any, **kwargs: Any) -> float:  # noqa: ANN401 -- passed through
        lock_free.append(write_lock_free(data_dir.database))
        return measure(*args, **kwargs)

    monkeypatch.setattr(blanks, "written_ink", checked)
    check(client, messy, "1")
    assert lock_free == [True] * 10  # once per copy


def test_the_teachers_choice_stays_until_it_matches_what_trace_measured(
    client: TestClient, session: Session, messy: int
) -> None:
    blank: Json = next(answer for answer in check(client, messy, "2") if answer["is_blank"])
    written: Json = next(answer for answer in check(client, messy, "2") if not answer["is_blank"])
    url: str = f"/api/answer-sheets/{blank['sheet_id']}/blank"

    not_blank: Response = client.put(url=url, json={"blank": False})
    assert not_blank.status_code == 200, not_blank.json()
    assert (not_blank.json()["is_blank"], not_blank.json()["blank_by_teacher"]) == (False, True)

    moved: list[Json] = template(client, messy, grow=GENEROUS + 1)  # measured again
    save_regions(client, form_of(client, messy), moved)
    again: Json = next(a for a in check(client, messy, "2") if a["sheet_id"] == blank["sheet_id"])
    assert (again["is_blank"], again["blank_by_teacher"]) == (False, True)
    assert again["ink"] < BLANK_INK / 10

    back: Json = client.put(url=url, json={"blank": True}).json()
    assert (back["is_blank"], back["blank_by_teacher"]) == (True, False)  # as TRACE measured
    other: Json = client.put(
        url=f"/api/answer-sheets/{written['sheet_id']}/blank", json={"blank": True}
    ).json()
    assert (other["is_blank"], other["blank_by_teacher"]) == (True, True)
    assert client.put(url=url, json={"blank": True}).status_code == 200  # no change

    payloads: list[Any] = list(
        session.scalars(select(AuditEvent.payload).where(AuditEvent.action == "blank_set"))
    )
    assert [payload["blank"] for payload in payloads] == [False, True, True]
    assert payloads[2]["ink"] > 10 * BLANK_INK


def test_the_copys_answers_show_whether_they_are_blank(client: TestClient, messy: int) -> None:
    copy_id: int = next(
        answer["copy_id"] for answer in check(client, messy, "3") if answer["is_blank"]
    )

    found: list[Json] = sheets(client, copy_id)

    assert [(s["is_blank"], s["blank_by_teacher"]) for s in found][2] == (True, False)
    assert all(s["ink"] is not None for s in found)


def test_blank_answers_change_only_while_the_scans_are_open(
    client: TestClient, session: Session, messy: int
) -> None:
    sheet_id = int(check(client, messy, "1")[0]["sheet_id"])
    url: str = f"/api/answer-sheets/{sheet_id}/blank"
    session.execute(statement=update(table=Exam).values(status="grading"))
    session.commit()

    locked: Response = client.put(url=url, json={"blank": True})
    missing: Response = client.put(url="/api/answer-sheets/999999/blank", json={"blank": True})

    assert (locked.status_code, locked.json()["code"]) == (409, "exam_locked")
    assert missing.status_code == 404


def test_an_answer_without_a_region_or_on_a_missing_page_isnt_measured(
    client: TestClient, messy: int
) -> None:
    first_exercise: int = exercises_of(client, messy)[0]
    without_first: list[Json] = [
        r for r in template(client, messy) if r["exercise_id"] != first_exercise
    ]
    save_regions(client, form_of(client, messy), without_first)
    scans: Json = scans_of(client, messy)
    strip: Json = strip_of(scans)
    for page in strip["pages"]:
        if page["id"] == scans["copies"][0]["page_ids"][-1]:
            page["copy_index"] = None  # the first copy's page 3 set aside
    assert arrange(client, messy, strip).status_code == 200

    first: list[Json] = check(client, messy, "1")
    third: list[Json] = check(client, messy, "3")

    assert {(a["ink"], a["is_blank"]) for a in first} == {(None, False)}
    assert (third[0]["page_missing"], third[0]["ink"], third[0]["is_blank"]) == (True, None, False)
    assert all(answer["ink"] is not None for answer in third[1:])


def test_a_missing_page_picture_leaves_its_answers_unmeasured_and_the_rest_works(
    client: TestClient, messy: int, settings: Settings
) -> None:
    """Spec §5: a file deleted by hand shows as missing; TRACE keeps working."""
    copy: Json = scans_of(client, messy)["copies"][0]
    page_id = int(copy["page_ids"][2])  # exercise 3's page
    DataDir(root=settings.data_dir).page_image(messy, page_id).unlink()

    third: list[Json] = check(client, messy, "3")

    assert third[0]["ink"] is None
    assert third[0]["is_blank"] is False  # not measured: the AI decides
    assert all(answer["ink"] is not None for answer in third[1:])
    picture: Response = client.get(url=third[0]["parts"][0]["picture_url"])
    assert picture.status_code == 404
    assert check(client, messy, "1")[0]["ink"] is not None  # its other pages still work
