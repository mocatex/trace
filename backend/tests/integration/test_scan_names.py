"""Scans keep their names on disk; those from before M15 get them at startup."""

import shutil
from collections.abc import Callable
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from tests.integration.test_scans_api import exam_with_scans_started, scans_of, upload_scans
from tests.integration.test_trash import post, trash
from trace_app.config import Settings
from trace_app.db.models.scan import Upload
from trace_app.main import create_app
from trace_app.storage.data_dir import DataDir


def upload_twice(
    client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]
) -> tuple[int, str]:
    folder, manifest = scan_sets("singles")
    exam_id: int = exam_with_scans_started(client)
    pdf: Path = folder / manifest.uploads[0].file
    for _ in range(2):
        assert upload_scans(client, exam_id, [pdf]).status_code == 201
    run_jobs()  # rendered: a busy upload or exam can't be deleted
    return exam_id, pdf.stem


def test_scans_are_found_by_exam_code_and_name(
    client: TestClient, scan_sets: ScanSets, data_dir: DataDir, run_jobs: Callable[[], None]
) -> None:
    exam_id, stem = upload_twice(client, scan_sets, run_jobs)
    code = str(client.get(url=f"/api/exams/{exam_id}").json()["exam_code"])
    folder: Path = data_dir.scans / code
    assert {p.name for p in folder.iterdir()} == {f"{stem}.pdf", f"{stem} (2).pdf"}

    own: Path = folder / "my notes.pdf"
    own.write_bytes(b"the teacher's")
    ids: list[int] = [u["id"] for u in scans_of(client, exam_id)["uploads"]]
    assert client.post(url="/api/uploads/delete", json={"ids": ids}).status_code == 204
    assert list(folder.iterdir()) == [own]


def test_files_from_before_get_their_names_at_startup(
    client: TestClient,
    scan_sets: ScanSets,
    data_dir: DataDir,
    settings: Settings,
    session: Session,
    run_jobs: Callable[[], None],
) -> None:
    exam_id, stem = upload_twice(client, scan_sets, run_jobs)
    ids: list[int] = [u["id"] for u in scans_of(client, exam_id)["uploads"]]
    code = str(client.get(url=f"/api/exams/{exam_id}").json()["exam_code"])
    named: dict[int, Path] = {
        ids[0]: data_dir.scan_file(code, f"{stem}.pdf"),
        ids[1]: data_dir.scan_file(code, f"{stem} (2).pdf"),
    }

    def as_before(old: Path, new: Path) -> None:
        old.mkdir(parents=True, exist_ok=True)
        (old / ".DS_Store").touch()  # Finder was here
        for id_, path in named.items():
            (new / path.name).rename(old / f"{id_}.pdf")
        session.execute(update(Upload).values(file_name=None))
        session.commit()

    as_before(data_dir.scans / str(exam_id), data_dir.scans / code)
    # TRACE had stopped after the first file was moved.
    shutil.move(data_dir.scans / str(exam_id) / f"{ids[0]}.pdf", named[ids[0]])
    with TestClient(create_app(settings)):
        pass
    assert all(path.is_file() for path in named.values())
    assert not (data_dir.scans / str(exam_id)).exists()

    post(client, "exams/delete", exam_id)
    [entry] = trash(client)
    [folder] = data_dir.trash.iterdir()
    as_before(folder / code / "scans", folder / code / "scans")
    with TestClient(create_app(settings)):
        pass
    post(client, "trash/restore", entry["id"])
    assert all(path.is_file() for path in named.values())
