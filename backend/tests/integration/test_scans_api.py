"""Uploading scans, the job that renders and splits them, and what the Scans step shows."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import ScanSets
from tests.helpers import (
    add_student,
    create_class,
    create_course,
    create_exam,
    create_exercise,
    create_module,
)
from trace_app.config import Settings
from trace_app.db.engine import create_session_factory
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.scan import Page
from trace_app.dev_scans import Manifest, Upload
from trace_app.jobs import render_scans
from trace_app.jobs.handler import JobContext
from trace_app.jobs.worker import JobWorker
from trace_app.main import create_app
from trace_app.services import scans
from trace_app.storage.data_dir import DataDir

type Json = dict[str, Any]


@pytest.fixture
def sessions(client: TestClient, engine: Engine) -> sessionmaker[Session]:
    return create_session_factory(engine=engine)


@pytest.fixture
def session(sessions: sessionmaker[Session]) -> Iterator[Session]:
    with sessions() as session:
        yield session


@pytest.fixture
def data_dir(settings: Settings) -> DataDir:
    return DataDir(root=settings.data_dir)


@pytest.fixture
def run_jobs(sessions: sessionmaker[Session], data_dir: DataDir) -> Callable[[], None]:
    """Runs every waiting job to its end, in this thread (as TRACE's worker would)."""
    worker = JobWorker(
        context=JobContext(session_factory=sessions, data_dir=data_dir),
        handlers={render_scans.TYPE: render_scans.RenderScans()},
    )

    def run() -> None:
        while worker.run_next():
            pass

    return run


def make_exam(client: TestClient, students: int = 11, variants: bool = False) -> int:
    """An exam whose scans have started, in a class with `students` active students."""
    class_id: int = create_class(client)
    for number in range(students):
        add_student(client, class_id, last=f"Muster{number}", first="Kim")
    course_id: int = create_course(client, class_id, create_module(client), term="2026/27")
    exam_id: int = create_exam(client, course_id)
    exam: Json = client.get(url=f"/api/exams/{exam_id}").json()
    create_exercise(client, form_id=exam["forms"][0]["id"])
    if variants:
        assert client.post(url=f"/api/exams/{exam_id}/variants", json={}).status_code == 201
    assert client.post(url=f"/api/exams/{exam_id}/start-scans").status_code == 200
    return exam_id


def upload(
    client: TestClient,
    exam_id: int,
    paths: list[Path],
    kind: str = "stack",
    **fields: object,
) -> Response:
    data: dict[str, object] = {"kind": kind, "pages_per_copy": 3} | fields
    return client.post(
        url=f"/api/exams/{exam_id}/uploads",
        data={key: value for key, value in data.items() if value is not None},
        files=[("files", (path.name, path.read_bytes(), "application/pdf")) for path in paths],
    )


def scans_of(client: TestClient, exam_id: int) -> Json:
    response: Response = client.get(url=f"/api/exams/{exam_id}/scans")
    assert response.status_code == 200
    return response.json()


def copies_by_source(found: Json) -> list[list[int]]:
    """Each copy as the 0-based pages of the uploaded file (one upload)."""
    source: dict[int, int] = {page["id"]: page["source_index"] for page in found["pages"]}
    return [[source[page_id] for page_id in copy["page_ids"]] for copy in found["copies"]]


def truth(manifest: Manifest, file: str) -> Upload:
    return next(upload for upload in manifest.uploads if upload.file == file)


def test_a_messy_stack_is_split_at_every_page_1_and_turned(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None], session: Session
) -> None:
    folder, manifest = scan_sets("messy")
    exam_id: int = make_exam(client)

    response: Response = upload(client, exam_id, [folder / "messy.pdf"])

    assert response.status_code == 201, response.json()
    (waiting,) = response.json()["uploads"]
    assert waiting["status"] == "processing"
    assert waiting["original_name"] == "messy.pdf"
    assert waiting["job_id"] is not None
    run_jobs()
    found: Json = scans_of(client, exam_id)
    (done,) = found["uploads"]
    assert (done["status"], done["split_method"]) == ("ready", "first_pages")
    expected: Upload = truth(manifest, "messy.pdf")
    assert copies_by_source(found) == [
        [page.index for page in copy.pages] for copy in expected.copies
    ]
    turned: list[int] = [page["source_index"] for page in found["pages"] if page["auto_rotated"]]
    assert turned == [p.index for copy in expected.copies for p in copy.pages if p.upside_down]
    assert all(page["rotation"] == 180 for page in found["pages"] if page["auto_rotated"])
    extra_sheet: list[int] = [
        copy["id"]
        for copy, truth_copy in zip(found["copies"], expected.copies, strict=True)
        if truth_copy.extra_sheet
    ]
    assert found["warnings"] == [
        {"code": "copy_page_count", "ids": extra_sheet, "count": 0},
        {"code": "fewer_copies", "ids": [], "count": 1},  # 11 students, 10 copies
    ]
    actions: list[str] = list(
        session.scalars(
            statement=select(AuditEvent.action).where(AuditEvent.entity_type == "upload")
        )
    )
    assert actions == ["created", "split"]


def test_the_empty_backs_of_a_duplex_scan_are_set_aside(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, manifest = scan_sets("duplex")
    exam_id: int = make_exam(client)

    assert upload(client, exam_id, [folder / "duplex.pdf"]).status_code == 201
    run_jobs()

    found: Json = scans_of(client, exam_id)
    aside: list[int] = [page["source_index"] for page in found["pages"] if page["set_aside"]]
    assert aside == truth(manifest, "duplex.pdf").empty_pages
    assert all(page["copy_id"] is None for page in found["pages"] if page["set_aside"])
    assert [len(copy["page_ids"]) for copy in found["copies"]] == [3] * 11
    assert found["warnings"] == []


def test_one_pdf_per_student_is_one_copy_each(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, manifest = scan_sets("singles")
    exam_id: int = make_exam(client, students=3)
    files: list[Path] = [folder / single.file for single in manifest.uploads]

    assert upload(client, exam_id, files, kind="per_student").status_code == 201
    run_jobs()

    found: Json = scans_of(client, exam_id)
    assert [u["split_method"] for u in found["uploads"]] == ["file"] * 3
    assert [u["original_name"] for u in found["uploads"]] == [path.name for path in files]
    assert [len(copy["page_ids"]) for copy in found["copies"]] == [3, 3, 3]
    turned: list[bool] = [page["auto_rotated"] for page in found["pages"]]
    assert turned == [p.upside_down for single in manifest.uploads for p in single.copies[0].pages]
    assert found["warnings"] == []


def test_variant_stacks_belong_to_their_variant_and_a_mixed_stack_to_none(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, _ = scan_sets("variants")
    exam_id: int = make_exam(client, students=8, variants=True)
    form_b = int(client.get(url=f"/api/exams/{exam_id}").json()["forms"][1]["id"])

    assert upload(client, exam_id, [folder / "variant-B.pdf"], form_id=form_b).status_code == 201
    assert upload(client, exam_id, [folder / "variant-A.pdf"]).status_code == 201  # mixed
    run_jobs()

    found: Json = scans_of(client, exam_id)
    assert [copy["form_id"] for copy in found["copies"]] == [form_b] * 4 + [None] * 4


def test_a_stack_without_clear_pages_1_is_split_by_count_and_again_when_it_changes(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None], session: Session
) -> None:
    folder, manifest = scan_sets("singles")
    exam_id: int = make_exam(client, students=1)
    assert upload(client, exam_id, [folder / manifest.uploads[0].file]).status_code == 201
    run_jobs()
    assert scans_of(client, exam_id)["uploads"][0]["split_method"] == "page_count"

    response: Response = client.put(
        url=f"/api/exams/{exam_id}/pages-per-copy", json={"pages_per_copy": 1}
    )

    assert response.status_code == 200
    assert response.json()["pages_per_copy"] == 1
    assert [len(copy["page_ids"]) for copy in response.json()["copies"]] == [1, 1, 1]
    edits = list(
        session.scalars(
            statement=select(AuditEvent.payload)
            .where(AuditEvent.action == "edited")
            .order_by(AuditEvent.id)
        )
    )
    assert edits == [
        {"pages_per_copy": {"from": None, "to": 3}},  # at the first upload
        {"pages_per_copy": {"from": 3, "to": 1}},
    ]
    too_many: Response = client.put(
        url=f"/api/exams/{exam_id}/pages-per-copy", json={"pages_per_copy": 51}
    )
    assert too_many.status_code == 422


def test_uploads_need_started_scans_pages_per_copy_and_a_readable_pdf(
    client: TestClient, scan_sets: ScanSets, data_dir: DataDir, tmp_path: Path
) -> None:
    folder, manifest = scan_sets("singles")
    single: Path = folder / manifest.uploads[0].file
    other_class: int = create_class(client, name="INF23b")
    course_id: int = create_course(
        client, other_class, create_module(client, code="m320"), "2026/27"
    )
    in_setup: int = create_exam(client, course_id, code="M319-INF23B-01")
    exam_id: int = make_exam(client)
    not_a_pdf: Path = tmp_path / "notes.pdf"
    not_a_pdf.write_bytes(b"just some text")

    assert upload(client, in_setup, [single]).json()["code"] == "scans_not_started"
    missing: Response = upload(client, exam_id, [single], pages_per_copy=None)
    assert missing.json()["code"] == "pages_per_copy_missing"
    broken: Response = upload(client, exam_id, [single, not_a_pdf])
    assert (broken.status_code, broken.json()["code"]) == (409, "scan_unreadable")
    assert "notes.pdf" in broken.json()["detail"]
    found: Json = scans_of(client, exam_id)
    assert (found["uploads"], found["pages"], found["pages_per_copy"]) == ([], [], None)
    assert not any(data_dir.scans.rglob("*.pdf"))  # the first, good file isn't kept either


def test_deleting_uploads_removes_pages_copies_and_files(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None], data_dir: DataDir
) -> None:
    folder, manifest = scan_sets("singles")
    exam_id: int = make_exam(client)
    files: list[Path] = [folder / single.file for single in manifest.uploads]
    first, second, _ = upload(client, exam_id, files, kind="per_student").json()["uploads"]

    refused: Response = client.post(url="/api/uploads/delete", json={"ids": [first["id"]]})
    assert (refused.json()["code"], refused.json()["ids"]) == ("upload_processing", [first["id"]])
    run_jobs()
    assert len(list(data_dir.pages.rglob("*.webp"))) == 2 * 9  # image and thumbnail per page
    response: Response = client.post(
        url="/api/uploads/delete", json={"ids": [first["id"], second["id"]]}
    )

    assert response.status_code == 204
    found: Json = scans_of(client, exam_id)
    assert len(found["uploads"]) == 1
    assert len(found["copies"]) == 1
    assert len(found["pages"]) == 3
    assert len(list(data_dir.pages.rglob("*.webp"))) == 2 * 3
    assert len(list(data_dir.scans.rglob("*.pdf"))) == 1


def test_a_new_upload_never_gets_the_ids_of_deleted_ones(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    """Else its pages would have the picture addresses of the deleted pages, and the page
    strip would keep showing the old pictures (SQLite AUTOINCREMENT, migration 0014)."""
    folder, manifest = scan_sets("singles")
    exam_id: int = make_exam(client)
    path: Path = folder / manifest.uploads[0].file
    upload(client, exam_id, [path], kind="per_student")
    run_jobs()
    old: Json = scans_of(client, exam_id)
    ids: list[int] = [u["id"] for u in old["uploads"]]
    assert client.post(url="/api/uploads/delete", json={"ids": ids}).status_code == 204

    upload(client, exam_id, [path], kind="per_student")
    run_jobs()
    new: Json = scans_of(client, exam_id)

    assert new["uploads"][0]["id"] > max(ids)
    assert min(p["id"] for p in new["pages"]) > max(p["id"] for p in old["pages"])
    assert min(c["id"] for c in new["copies"]) > max(c["id"] for c in old["copies"])
    old_urls: set[str] = {p["thumbnail_url"] for p in old["pages"]}
    assert not old_urls & {p["thumbnail_url"] for p in new["pages"]}


def test_back_to_setup_is_refused_while_there_are_scans(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, manifest = scan_sets("singles")
    exam_id: int = make_exam(client)
    (single,) = upload(client, exam_id, [folder / manifest.uploads[0].file]).json()["uploads"]
    run_jobs()

    refused: Response = client.post(url=f"/api/exams/{exam_id}/back-to-setup")
    client.post(url="/api/uploads/delete", json={"ids": [single["id"]]})
    allowed: Response = client.post(url=f"/api/exams/{exam_id}/back-to-setup")

    assert (refused.status_code, refused.json()["code"]) == (409, "exam_has_scans")
    assert allowed.status_code == 200


def test_page_images_are_served_by_their_page_id(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> None:
    folder, manifest = scan_sets("singles")
    exam_id: int = make_exam(client)
    upload(client, exam_id, [folder / manifest.uploads[0].file])
    waiting: Json = scans_of(client, exam_id)["pages"][0]
    assert client.get(url=waiting["thumbnail_url"]).status_code == 404  # not rendered yet
    run_jobs()
    page: Json = scans_of(client, exam_id)["pages"][0]

    image: Response = client.get(url=page["image_url"])
    thumbnail: Response = client.get(url=page["thumbnail_url"])
    again: Response = client.get(
        url=page["thumbnail_url"], headers={"If-None-Match": thumbnail.headers["etag"]}
    )

    assert (image.status_code, image.headers["content-type"]) == (200, "image/webp")
    assert image.headers["cache-control"] == "no-cache"
    assert len(thumbnail.content) < len(image.content)
    assert (page["width"], page["height"]) == (1655, 2339)  # A4 at 200 dpi
    assert again.status_code == 304
    assert client.get(url="/api/pages/999/image").status_code == 404


def test_rendering_continues_after_a_stop_without_doing_pages_twice(
    client: TestClient,
    scan_sets: ScanSets,
    run_jobs: Callable[[], None],
    sessions: sessionmaker[Session],
    data_dir: DataDir,
) -> None:
    folder, manifest = scan_sets("singles")
    exam_id: int = make_exam(client)
    response: Response = upload(client, exam_id, [folder / manifest.uploads[0].file])
    job_id = int(response.json()["uploads"][0]["job_id"])
    with sessions() as session:
        _, pending = scans.rendering_plan(session, job_id)
    scans.render_page(sessions, data_dir, page_id=pending[0])  # done before "the stop"

    with sessions() as session:
        total, still = scans.rendering_plan(session, job_id)
    run_jobs()

    assert (total, still) == (3, pending[1:])
    with sessions() as session:
        assert all(page.rendered for page in session.scalars(statement=select(Page)))
    assert len(scans_of(client, exam_id)["copies"]) == 1


def test_startup_removes_scan_files_without_an_upload(
    client: TestClient, settings: Settings, data_dir: DataDir
) -> None:
    stray: list[Path] = [data_dir.scan_file(9, 9), data_dir.page_thumbnail(9, 9)]
    for path in stray:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")

    with TestClient(create_app(settings)):
        pass  # a second start on the same data

    assert not any(path.exists() for path in stray)


def test_no_uploads_while_the_class_is_archived(client: TestClient, scan_sets: ScanSets) -> None:
    folder, manifest = scan_sets("singles")
    exam_id: int = make_exam(client)
    class_id = int(client.get(url=f"/api/exams/{exam_id}").json()["course"]["school_class"]["id"])
    client.post(url="/api/classes/archive", json={"ids": [class_id]})

    response: Response = upload(client, exam_id, [folder / manifest.uploads[0].file])

    assert (response.status_code, response.json()["code"]) == (409, "class_archived")
