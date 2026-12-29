"""The release of an exam (M12 step 3a): only once the review is done; then every student has a
report file with a token, an optional deadline that can change later, and a tick once it's sent.
Until the first is sent, the release can be taken back."""

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.integration.test_pseudonymization import Ready
from tests.integration.test_reports import report, reports_of, set_texts
from tests.integration.test_review_decisions import approve, overview, own
from tests.integration.test_teacher_notes import graded, save, work
from trace_app.db.models.audit import AuditEvent
from trace_app.storage.data_dir import DataDir

type Json = Any

__all__: list[str] = ["graded", "work"]  # fixtures


def review_done(client: TestClient, exam_id: int) -> bool:
    return bool(client.get(url=f"/api/exams/{exam_id}").json()["review_done"])


def release(client: TestClient, exam_id: int, deadline: str | None = None) -> Response:
    return client.post(url=f"/api/exams/{exam_id}/release", json={"deadline": deadline})


def set_deadline(client: TestClient, exam_id: int, deadline: str | None) -> Response:
    url: str = f"/api/exams/{exam_id}/releases/1/deadline"
    return client.put(url=url, json={"deadline": deadline})


def send(client: TestClient, copy_id: int, sent: bool = True) -> Response:
    return client.put(url=f"/api/copies/{copy_id}/report/sent", json={"sent": sent})


def files(data_dir: DataDir) -> list[Path]:
    return sorted((data_dir.root / "reports").rglob("*.html"))


def check_everything(client: TestClient, exam_id: int) -> None:
    """Approves the review set and marks every observation as seen."""
    found: Json = overview(client, exam_id)
    grades: list[int] = [i["grade_id"] for i in found["items"] if i["state"] == "open"]
    assert approve(client, exam_id, *grades).status_code == 200
    for exercise in found["exercises"]:
        for observation in exercise["observations"]:
            url: str = f"/api/exams/{exam_id}/review/observations/{observation['id']}"
            assert client.put(url=url, json={"seen": True}).status_code == 200


@pytest.fixture
def checked(exam: Ready, client: TestClient, graded: list[Json]) -> Ready:
    """The exam graded, in the review, and everything checked."""
    check_everything(client, exam.id)
    return exam


def test_the_review_is_done_once_everything_is_checked(
    exam: Ready, client: TestClient, graded: list[Json]
) -> None:
    assert not review_done(client, exam.id)
    refused: Response = release(client, exam.id)
    assert (refused.status_code, refused.json()["code"]) == (409, "review_not_done")
    check_everything(client, exam.id)
    assert review_done(client, exam.id)

    # A note puts an answer's grade out of date: something is left to do again.
    save(client, int(graded[0]["sheet_id"]), "The student wrote x = 5, not x = 3.")
    assert not review_done(client, exam.id)


def test_a_grade_on_its_way_holds_the_release_up(
    checked: Ready, client: TestClient, graded: list[Json]
) -> None:
    """Its points would come after the reports are made."""
    sheet: int = int(next(r["sheet_id"] for r in graded if r["state"] == "graded"))
    job: Json = client.post(url=f"/api/answer-sheets/{sheet}/regrade").json()["regrading"]
    assert [j["id"] for j in overview(client, checked.id)["grading"]] == [job["id"]]
    assert not review_done(client, checked.id)
    assert release(client, checked.id).json()["code"] == "review_not_done"
    client.post(url=f"/api/jobs/{job['id']}/cancel")
    assert review_done(client, checked.id)


def test_the_release_makes_a_file_per_student(
    checked: Ready, client: TestClient, data_dir: DataDir
) -> None:
    before: Json = reports_of(client, checked.id)
    assert before["releases"] == []
    assert all(c["report"] is None for c in before["copies"])

    found: Json = release(client, checked.id, "2027-01-15").json()
    assert [(r["number"], r["deadline"]) for r in found["releases"]] == [(1, "2027-01-15")]
    exam: Json = client.get(url=f"/api/exams/{checked.id}").json()
    assert (exam["status"], exam["review_done"]) == ("released", True)
    names: list[str] = sorted(c["report"]["file_name"] for c in found["copies"])
    assert [f.name for f in files(data_dir)] == names
    assert files(data_dir)[0].parent.parent.name == exam["exam_code"]
    tokens: set[str] = set()
    for copy in found["copies"]:
        name: str = str(copy["report"]["file_name"])
        assert name.startswith(f"{copy['student']['last_name']}_{copy['student']['first_name']}_")
        html: str = report(client, copy["copy_id"])
        assert "2027" in html
        assert 'class="preview"' not in html
        tokens |= set(re.findall(r'"report_token": "(\w+)"', html))
    assert len(tokens) == len(names)
    assert all(len(token) == 24 for token in tokens)


def test_nothing_changes_after_the_release(
    checked: Ready, client: TestClient, graded: list[Json]
) -> None:
    release(client, checked.id)
    sheet: int = int(graded[0]["sheet_id"])
    for refused in (
        own(client, sheet),
        set_texts(client, checked.id, "Hi", ""),
        release(client, checked.id),
        save(client, sheet, "A note"),
    ):
        assert refused.status_code == 409, refused.text


def test_reports_to_download(checked: Ready, client: TestClient, data_dir: DataDir) -> None:
    url: str = f"/api/exams/{checked.id}/reports.zip"
    assert client.get(url=url).json()["code"] == "exam_not_released"
    release(client, checked.id)
    files(data_dir)[0].unlink()  # deleted by hand: made again
    zipped: Response = client.get(url=url)
    assert zipped.headers["content-disposition"].endswith('.zip"')
    with zipfile.ZipFile(file=io.BytesIO(zipped.content)) as archive:
        assert sorted(archive.namelist()) == [f.name for f in files(data_dir)]
        assert len(archive.namelist()) == len(checked.copies)

    copy: Json = reports_of(client, checked.id)["copies"][0]
    one: Response = client.get(url=f"/api/copies/{copy['copy_id']}/report?download=true")
    name: str = str(copy["report"]["file_name"])
    assert one.headers["content-disposition"] == f'attachment; filename="{name}"'


def test_a_deadline_set_later_is_in_the_reports_not_sent_yet(
    checked: Ready, client: TestClient
) -> None:
    release(client, checked.id)
    first, second = checked.copies[:2]
    without: str = report(client, first)
    assert '"deadline": null' in without
    send(client, first)
    found: Json = set_deadline(client, checked.id, "2027-01-15").json()
    assert found["releases"][0]["deadline"] == "2027-01-15"
    shown: dict[int, str | None] = {
        c["copy_id"]: c["report"]["file_deadline"] for c in found["copies"]
    }
    assert shown[first] is None
    assert shown[second] == "2027-01-15"
    assert report(client, first) == without
    assert '"deadline": "2027-01-15"' in report(client, second)

    # The tick was a mistake: that report gets the deadline too.
    send(client, first, sent=False)
    assert '"deadline": "2027-01-15"' in report(client, first)
    assert set_deadline(client, checked.id, None).json()["releases"][0]["deadline"] is None
    assert '"deadline": null' in report(client, second)


def test_the_release_can_be_taken_back_until_a_report_is_sent(
    checked: Ready, client: TestClient, data_dir: DataDir, session: Session
) -> None:
    url: str = f"/api/exams/{checked.id}/release"
    assert client.delete(url=url).json()["code"] == "exam_not_released"
    release(client, checked.id)
    copy: int = checked.copies[0]
    assert send(client, copy).status_code == 200
    refused: Response = client.delete(url=url)
    assert (refused.status_code, refused.json()["code"]) == (409, "reports_sent")
    assert refused.json()["ids"] == [copy]

    send(client, copy, sent=False)
    assert client.delete(url=url).json()["releases"] == []
    assert files(data_dir) == []
    assert client.get(url=f"/api/exams/{checked.id}").json()["status"] == "review"
    assert send(client, copy).status_code == 404
    assert release(client, checked.id).status_code == 200
    actions: list[str] = list(session.scalars(select(AuditEvent.action)))
    assert actions.count("released") == 2
    assert actions.count("release_taken_back") == 1


def test_all_reports_ticked_as_sent_at_once(checked: Ready, client: TestClient) -> None:
    release(client, checked.id)
    first: int = checked.copies[0]
    send(client, first)
    url: str = f"/api/exams/{checked.id}/reports/sent"

    def times(found: Json) -> dict[int, str | None]:
        return {c["copy_id"]: c["report"]["sent_at"] for c in found["copies"]}

    before: str | None = times(reports_of(client, checked.id))[first]
    sent: dict[int, str | None] = times(client.put(url=url, json={"sent": True}).json())
    assert all(sent.values())
    assert sent[first] == before  # sent earlier
    assert not any(times(client.put(url=url, json={"sent": False}).json()).values())
