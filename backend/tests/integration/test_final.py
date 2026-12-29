"""Finishing an exam (M13 step 3): only once nothing contested is open; then everyone has a final
report without the form, the overview has everyone's results, and nothing can change until the
exam is opened again."""

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from tests.integration.test_pseudonymization import Ready
from tests.integration.test_release import checked, files, send, set_deadline
from tests.integration.test_reports import reports_of
from tests.integration.test_review_decisions import overview as review
from tests.integration.test_teacher_notes import graded, work
from tests.integration.test_veto_regrades import (
    REPLY,
    compare,
    grade_again,
    other_points,
    points_of,
)
from tests.integration.test_vetoes import REASON, hand_in, released, veto
from trace_app.storage.data_dir import DataDir

type Json = Any

__all__: list[str] = ["checked", "graded", "released", "work"]  # fixtures


def finish(client: TestClient, exam_id: int) -> Response:
    return client.post(url=f"/api/exams/{exam_id}/final")


def final(client: TestClient, exam_id: int) -> Json:
    return client.get(url=f"/api/exams/{exam_id}/final").json()


def final_report(client: TestClient, copy_id: int) -> str:
    found: Response = client.get(url=f"/api/copies/{copy_id}/final-report")
    assert found.status_code == 200, found.text
    return found.text


def refusal(response: Response) -> tuple[int, str]:
    return response.status_code, str(response.json()["code"])


@pytest.fixture
def contested(released: Ready, client: TestClient) -> Json:
    """The first copy's first exercise, contested."""
    text: str = veto(client, released.copies[0], REASON)
    return hand_in(client, released.id, text).json()["items"][0]


@pytest.fixture
def finished(released: Ready, client: TestClient, contested: Json) -> Ready:
    """That one graded again with other points, and the exam finished."""
    old: Json = points_of(client, released.id, contested)
    grade_again(client, contested, other_points(old["points"]))
    compare(client, released.id)
    assert finish(client, released.id).status_code == 200
    return released


def test_an_exam_finishes_once_everything_contested_counts(
    released: Ready, client: TestClient, contested: Json
) -> None:
    assert refusal(finish(client, released.id)) == (409, "vetoes_open")
    grade_again(client, contested, 1)
    assert refusal(finish(client, released.id)) == (409, "vetoes_not_compared")
    assert final(client, released.id) == {"copies": [], "absent": []}  # no names yet
    compare(client, released.id)
    found: Response = finish(client, released.id)
    assert found.status_code == 200, found.text
    assert client.get(url=f"/api/exams/{released.id}").json()["status"] == "final"
    assert refusal(finish(client, released.id)) == (409, "exam_final")


def test_only_a_released_exam_can_finish(checked: Ready, client: TestClient) -> None:
    assert refusal(finish(client, checked.id)) == (409, "exam_not_released")
    assert refusal(client.delete(url=f"/api/exams/{checked.id}/final")) == (409, "exam_not_final")
    late = client.get(url=f"/api/copies/{checked.copies[0]}/final-report")
    assert late.status_code == 404


def test_the_overview_has_everyones_final_result(
    finished: Ready, client: TestClient, contested: Json
) -> None:
    found: Json = final(client, finished.id)
    totals: Json = {c["copy_id"]: c for c in review(client, finished.id)["copies"]}
    assert len(found["copies"]) == len(finished.copies)
    for copy in found["copies"]:
        assert copy["student"]["last_name"]
        assert (copy["points"], copy["mark"]) == (
            totals[copy["copy_id"]]["points"],
            totals[copy["copy_id"]]["mark"],
        )
        assert sum(a["points"] for a in copy["answers"]) == copy["points"]
        assert copy["contested"] == (copy["copy_id"] == contested["copy_id"])
    [vetoed] = [a for c in found["copies"] for a in c["answers"] if a["vetoed"]]
    assert vetoed["exercise_id"] == contested["exercise_id"]


def test_final_reports_show_what_was_graded_again_and_have_no_form(
    finished: Ready, client: TestClient, data_dir: DataDir, contested: Json
) -> None:
    copy = int(contested["copy_id"])
    html: str = final_report(client, copy)
    assert REASON in html
    assert REPLY in html
    assert "data-contest" not in html
    assert "contest-form" not in html
    assert not re.search(r"Provisorische, KI|Provisional, AI", string=html)
    other: str = final_report(client, next(c for c in finished.copies if c != copy))
    assert REPLY not in other
    assert "data-contest" not in other

    # Beside the first ones, which stay as they are; a missing one is made again.
    finals: list[Path] = [f for f in files(data_dir) if f.parent.name == "final"]
    assert len(finals) == len(finished.copies)
    assert all(f.name.endswith("_final.html") for f in finals)
    assert len(files(data_dir)) == 2 * len(finals)
    assert REPLY not in client.get(url=f"/api/copies/{copy}/report").text
    for file in finals:
        file.unlink()
    assert final_report(client, copy) == html
    packed: Response = client.get(url=f"/api/exams/{finished.id}/final-reports.zip")
    with zipfile.ZipFile(io.BytesIO(packed.content)) as archive:
        assert archive.namelist() == [f.name for f in finals]
    assert packed.headers["content-disposition"].endswith('_final.zip"')


def test_a_finished_exam_is_read_only(finished: Ready, client: TestClient, contested: Json) -> None:
    copy: int = finished.copies[1]
    exam: str = f"/api/exams/{finished.id}"
    for refused in (
        hand_in(client, finished.id, "{}"),
        set_deadline(client, finished.id, "2027-03-01"),
        send(client, copy),
        compare(client, finished.id),
        grade_again(client, contested, 1),
        client.delete(url=f"{exam}/release"),
        client.post(url=f"{exam}/back-to-released"),
    ):
        assert refused.status_code in {404, 409}, refused.request.url
        if refused.status_code == 409:
            assert refused.json()["code"] == "exam_final", refused.request.url
    assert client.get(url=exam).json()["status"] == "final"


def test_final_reports_are_ticked_off_as_sent(
    finished: Ready, client: TestClient, contested: Json
) -> None:
    def sent(found: Json) -> set[int]:
        return {c["copy_id"] for c in found["copies"] if c["report"]["sent_at"] is not None}

    other: int = next(c for c in finished.copies if c != contested["copy_id"])
    url: str = f"/api/exams/{finished.id}/final-reports/sent"
    assert sent(client.put(url=url, json={"sent": True}).json()) == {contested["copy_id"]}
    one: Response = client.put(url=f"/api/copies/{other}/final-report/sent", json={"sent": True})
    assert sent(one.json()) == {contested["copy_id"], other}
    assert sent(client.put(url=url, json={"sent": False}).json()) == {other}
    first: Json = reports_of(client, finished.id)["copies"]
    assert all(c["report"]["sent_at"] is None for c in first)  # their own ticks


def test_an_exam_opened_again_takes_another_file(
    finished: Ready, client: TestClient, data_dir: DataDir, contested: Json
) -> None:
    found: Response = client.delete(url=f"/api/exams/{finished.id}/final")
    assert found.json()["copies"] == []
    assert client.get(url=f"/api/exams/{finished.id}").json()["status"] == "released"
    assert not [f for f in files(data_dir) if f.parent.name == "final"]

    other: int = next(c for c in finished.copies if c != contested["copy_id"])
    items: Json = hand_in(client, finished.id, veto(client, other, REASON)).json()["items"]
    assert sorted(i["state"] for i in items) == ["compared", "open"]
    grade_again(client, next(i for i in items if i["state"] == "open"), 1)
    compare(client, finished.id)
    assert finish(client, finished.id).status_code == 200
    assert REPLY in final_report(client, other)
