"""Archiving single exams, and files deleted by hand (M14 step 2)."""

import shutil
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from tests.helpers import create_class, create_course, create_exam, create_module, sheets
from tests.integration.test_final import finish
from tests.integration.test_pseudonymization import Ready
from tests.integration.test_release import checked, release, send
from tests.integration.test_reports import report
from tests.integration.test_teacher_notes import graded, work
from tests.integration.test_trash import code_of, post
from trace_app.db.models.job import Job
from trace_app.storage.data_dir import DataDir

type Json = Any

__all__: list[str] = ["checked", "graded", "work"]  # fixtures


def listed(client: TestClient, archived: bool) -> list[int]:
    return [e["id"] for e in client.get(f"/api/exams?archived={str(archived).lower()}").json()]


def test_an_archived_exam_is_read_only_but_its_marks_count(
    checked: Ready, client: TestClient
) -> None:
    release(client, checked.id)
    exam: Json = client.get(url=f"/api/exams/{checked.id}").json()
    gradebook: str = f"/api/courses/{exam['course']['id']}/gradebook"
    before: Json = client.get(url=gradebook).json()

    assert post(client, "exams/archive", checked.id).status_code == 204
    assert (listed(client, archived=False), listed(client, archived=True)) == ([], [checked.id])
    assert client.get(url=gradebook).json()["rows"] == before["rows"]
    assert code_of(send(client, checked.copies[0])) == (409, "exam_archived")
    assert code_of(finish(client, checked.id)) == (409, "exam_archived")
    assert report(client, checked.copies[0])  # still there to look at

    assert post(client, "exams/unarchive", checked.id).status_code == 204
    assert listed(client, archived=False) == [checked.id]
    assert send(client, checked.copies[0]).status_code == 200


def test_the_archive_has_the_exams_of_archived_classes_too(
    client: TestClient, session: Session
) -> None:
    class_id: int = create_class(client)
    course_id: int = create_course(client, class_id, create_module(client), term="HS26")
    own: int = create_exam(client, course_id)
    other: int = create_exam(client, course_id, title="Other")
    post(client, "exams/archive", own)
    assert (listed(client, archived=False), listed(client, archived=True)) == ([other], [own])
    post(client, "classes/archive", class_id)
    assert listed(client, archived=True) == [other, own]
    post(client, "classes/unarchive", class_id)
    assert listed(client, archived=True) == [own]

    # It can be deleted, and comes back archived.
    assert post(client, "exams/delete", own).status_code == 204
    post(client, "trash/restore", client.get(url="/api/trash").json()[0]["id"])
    assert listed(client, archived=True) == [own]

    session.add(Job(type="grade", exam_id=other, status="paused", payload={}))
    session.commit()
    assert code_of(post(client, "exams/archive", other)) == (409, "exam_busy")


def first_page(found: Json) -> Json:
    """Wherever the scans' answer lists its pages."""
    if isinstance(found, dict):
        if "thumbnail_url" in found:
            return found
        found = list(found.values())
    if isinstance(found, list):
        return next((page for part in found if (page := first_page(part))), None)
    return None


def test_trace_works_on_without_the_scans(
    checked: Ready, client: TestClient, data_dir: DataDir
) -> None:
    """Deleted in Finder: the pictures are missing, everything else goes on."""
    page: Json = first_page(client.get(url=f"/api/exams/{checked.id}/scans").json())
    assert client.get(url=page["image_url"]).status_code == 200
    shutil.rmtree(data_dir.scans)
    shutil.rmtree(data_dir.pages)

    for url in (page["image_url"], page["thumbnail_url"]):
        assert client.get(url=url).status_code == 404
    [sheet, *_] = sheets(client, checked.copies[0])
    assert all(client.get(url=p["picture_url"]).status_code == 404 for p in sheet["parts"])
    for view in ("", "/scans", "/matching", "/grading", "/review", "/reports"):
        found: Response = client.get(url=f"/api/exams/{checked.id}{view}")
        assert found.status_code == 200, view
    assert release(client, checked.id).status_code == 200
    html: str = report(client, checked.copies[0])
    assert "Von dieser Seite gibt es kein Bild." in html or "no picture of this page" in html
