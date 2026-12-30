"""The trash (M14 step 1): deleted exams and classes are gone everywhere, come back whole, or are
deleted for good with their files and rows."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from tests.helpers import create_class, create_course, create_exam, create_module
from tests.integration.test_pseudonymization import Ready
from tests.integration.test_release import checked, release
from tests.integration.test_reports import report
from tests.integration.test_teacher_notes import graded, work
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam
from trace_app.db.models.job import Job
from trace_app.storage.data_dir import DataDir

type Json = Any

__all__: list[str] = ["checked", "graded", "work"]  # fixtures

KEPT: set[str] = {"alembic_version", "sqlite_sequence", "module", "setting"}


@pytest.fixture
def released(checked: Ready, client: TestClient) -> Ready:
    assert release(client, checked.id).status_code == 200
    return checked


def trash(client: TestClient) -> list[Json]:
    return client.get(url="/api/trash").json()


def post(client: TestClient, what: str, *ids: int) -> Response:
    return client.post(url=f"/api/{what}", json={"ids": list(ids)})


def code_of(response: Response) -> tuple[int, str]:
    return response.status_code, str(response.json()["code"])


def exam_files(data_dir: DataDir) -> list[str]:
    """The files of exams in their usual place."""
    return sorted(
        str(path.relative_to(data_dir.root))
        for folder in ("scans", "internal/pages", "reports", "internal/imports")
        for path in (data_dir.root / folder).rglob("*")
        if path.is_file()
    )


def row_counts(data_dir: DataDir) -> dict[str, int]:
    with sqlite3.connect(data_dir.database) as connection:
        tables = [
            r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
        counts = {t: connection.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
    connection.close()
    return {table: count for table, count in counts.items() if count}


def class_of(client: TestClient, exam_id: int) -> int:
    return int(client.get(url=f"/api/exams/{exam_id}").json()["course"]["school_class"]["id"])


def test_a_deleted_exam_is_gone_everywhere_and_comes_back_whole(
    released: Ready, client: TestClient, data_dir: DataDir
) -> None:
    exam: Json = client.get(url=f"/api/exams/{released.id}").json()
    course: str = f"/api/courses/{exam['course']['id']}"
    before: list[str] = exam_files(data_dir)
    assert {Path(name).parts[0] for name in before} == {"scans", "internal", "reports"}
    html: str = report(client, released.copies[0])

    assert post(client, "exams/delete", released.id).status_code == 204
    assert code_of(client.get(url=f"/api/exams/{released.id}")) == (404, "exam_not_found")
    assert client.get(url="/api/exams").json() == []
    assert client.get(url=f"{course}/exams").json() == []
    assert client.get(url=f"{course}/gradebook").json()["exams"] == []
    [entry] = trash(client)
    assert (entry["kind"], entry["name"], entry["exam_code"]) == (
        "exam",
        exam["title"],
        exam["exam_code"],
    )
    assert (entry["copies"], entry["class_entry_id"]) == (3, None)
    assert exam_files(data_dir) == []
    [folder] = data_dir.trash.iterdir()
    assert folder.name.endswith(exam["exam_code"])
    assert {p.name for p in (folder / exam["exam_code"]).iterdir()} == {"scans", "pages", "reports"}

    assert post(client, "trash/restore", entry["id"]).status_code == 204
    assert trash(client) == []
    assert exam_files(data_dir) == before
    assert list(data_dir.trash.iterdir()) == []
    assert client.get(url=f"/api/exams/{released.id}").json() == exam
    assert report(client, released.copies[0]) == html


def test_deleting_for_good_leaves_nothing_of_the_class(
    released: Ready, client: TestClient, data_dir: DataDir
) -> None:
    class_id: int = class_of(client, released.id)
    [listed] = client.get(url="/api/classes").json()
    assert (listed["course_count"], listed["exam_count"]) == (1, 1)
    course_id: int = int(client.get(url=f"/api/exams/{released.id}").json()["course"]["id"])
    earlier: int = create_exam(client, course_id, title="Earlier")
    post(client, "exams/delete", earlier)
    assert post(client, "classes/delete", class_id).status_code == 204
    for what in ("classes", "courses", "exams"):
        assert client.get(url=f"/api/{what}").json() == []
    [entry, before] = trash(client)
    assert (entry["kind"], entry["courses"], entry["exams"], entry["exams_before"]) == (
        "class",
        1,
        1,
        1,
    )
    assert entry["copies"] == 3
    assert before["class_entry_id"] == entry["id"]
    assert code_of(post(client, "trash/restore", before["id"])) == (409, "class_in_trash")

    assert post(client, "trash/delete", entry["id"]).status_code == 204
    assert trash(client) == []
    assert exam_files(data_dir) == []
    assert list(data_dir.trash.iterdir()) == []
    left: dict[str, int] = row_counts(data_dir)
    left.pop("audit_event", None)  # the module's own
    assert left.keys() <= KEPT


def test_deleting_an_exam_for_good_keeps_the_class(
    released: Ready, client: TestClient, session: Session
) -> None:
    class_id: int = class_of(client, released.id)
    post(client, "exams/delete", released.id)
    [entry] = trash(client)
    assert post(client, "trash/delete", entry["id"]).status_code == 204
    assert client.get(url=f"/api/classes/{class_id}").status_code == 200
    assert session.scalars(select(AuditEvent).where(AuditEvent.exam_id == released.id)).all() == []


def test_a_class_comes_back_with_what_went_along(client: TestClient) -> None:
    class_id: int = create_class(client)
    course_id: int = create_course(client, class_id, create_module(client), term="HS26")
    along: int = create_exam(client, course_id)
    before: int = create_exam(client, course_id, title="Before")
    post(client, "exams/delete", before)
    post(client, "classes/delete", class_id)
    [entry, own] = trash(client)

    post(client, "trash/restore", entry["id"])
    assert [e["id"] for e in client.get(url="/api/exams").json()] == [along]
    [still] = trash(client)
    assert (still["id"], still["class_entry_id"]) == (own["id"], None)

    # Or both together.
    post(client, "classes/delete", class_id)
    assert post(client, "trash/restore", *(e["id"] for e in trash(client))).status_code == 204
    assert {e["id"] for e in client.get(url="/api/exams").json()} == {along, before}


def test_names_in_the_trash_stay_taken(client: TestClient) -> None:
    class_id: int = create_class(client, "INF23a")
    module_id: int = create_module(client)
    course_id: int = create_course(client, class_id, module_id, term="HS26")
    exam_id: int = create_exam(client, course_id, code="T-1")
    post(client, "exams/delete", exam_id)
    body: Json = {"title": "Again", "exam_date": "2026-11-03", "exam_code": "T-1"}
    again: Response = client.post(url=f"/api/courses/{course_id}/exams", json=body)
    assert code_of(again) == (409, "exam_code_in_trash")
    # A course isn't empty while one of its exams could be restored.
    assert code_of(post(client, "courses/delete", course_id)) == (409, "course_has_exams")
    post(client, "classes/delete", class_id)
    assert code_of(client.post(url="/api/classes", json={"name": "inf23A"})) == (
        409,
        "class_name_in_trash",
    )
    assert code_of(post(client, "modules/delete", module_id)) == (409, "module_in_use")


def test_work_going_on_must_finish_first(client: TestClient, session: Session) -> None:
    class_id: int = create_class(client)
    course_id: int = create_course(client, class_id, create_module(client), term="HS26")
    exam_id: int = create_exam(client, course_id)
    session.add(Job(type="grade", exam_id=exam_id, status="running", payload={}))
    session.commit()
    assert code_of(post(client, "exams/delete", exam_id)) == (409, "exam_busy")
    assert code_of(post(client, "classes/delete", class_id)) == (409, "exam_busy")
    assert trash(client) == []

    session.execute(update(Job).values(status="paused"))
    session.commit()
    assert post(client, "exams/delete", exam_id).status_code == 204
    session.expire_all()
    assert session.scalars(select(Job.status)).all() == ["cancelled"]


def test_an_archived_class_can_be_deleted_but_not_its_exams(client: TestClient) -> None:
    class_id: int = create_class(client)
    course_id: int = create_course(client, class_id, create_module(client), term="HS26")
    exam_id: int = create_exam(client, course_id)
    post(client, "classes/archive", class_id)
    assert code_of(post(client, "exams/delete", exam_id)) == (409, "class_archived")
    assert post(client, "classes/delete", class_id).status_code == 204


def test_files_left_in_their_old_place_are_found(
    released: Ready, client: TestClient, data_dir: DataDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TRACE stopped after the deletion, before the files had moved."""
    before: list[str] = exam_files(data_dir)
    with monkeypatch.context() as patch:
        patch.setattr("trace_app.storage.trash_files.to_trash", lambda *_: None)
        post(client, "exams/delete", released.id)
    assert exam_files(data_dir) == before
    post(client, "trash/restore", trash(client)[0]["id"])
    assert exam_files(data_dir) == before
    with monkeypatch.context() as patch:
        patch.setattr("trace_app.storage.trash_files.to_trash", lambda *_: None)
        post(client, "exams/delete", released.id)
    post(client, "trash/delete", trash(client)[0]["id"])
    assert exam_files(data_dir) == []


def test_queries_leave_the_trash_out_unless_asked(client: TestClient, session: Session) -> None:
    course_id: int = create_course(client, create_class(client), create_module(client), term="HS26")
    exam_id: int = create_exam(client, course_id)
    post(client, "exams/delete", exam_id)
    assert session.get(Exam, exam_id) is None
    assert session.get(Exam, exam_id, execution_options={"with_trash": True}) is not None
