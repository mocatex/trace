from pathlib import Path

import pytest
from sqlalchemy.engine.base import Engine
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from trace_app.db.engine import create_db_engine
from trace_app.dev_data import rebuild
from trace_app.services import classes, courses, exams, modules, scans
from trace_app.storage.data_dir import DataDir
from trace_app.storage.lock import DataDirInUseError, DataDirLock


def test_rebuild_replaces_everything_with_a_fresh_database(
    tmp_path: Path, scan_sets: ScanSets
) -> None:
    data_dir = DataDir(root=tmp_path)
    (tmp_path / "scans" / "9").mkdir(parents=True)
    (tmp_path / "scans" / "9" / "old.pdf").write_text(data="old")
    data_dir.database.write_text(data="not a database")
    for name in ("messy", "clean"):
        scan_sets(name)  # generated once for all tests, not in every rebuild

    revision: str | None = rebuild(data_dir, scan_sets=scan_sets.root)

    assert revision is not None
    assert not (tmp_path / "scans" / "9").exists()
    engine: Engine = create_db_engine(path=data_dir.database)
    with Session(bind=engine) as session:
        assert len(classes.list_classes(session)) == 3
        assert len(classes.list_classes(session, archived=True)) == 1
        assert len(modules.list_modules(session)) == 4
        assert len(courses.list_courses_of_class(session, class_id=1)) == 3
        listed: dict[str, int] = {e.title: e.id for e in exams.list_exams(session)}
        for title, copies, warnings in [
            ("Test 1: Grundlagen", 10, ["copy_page_count", "fewer_copies"]),  # messy stack
            ("Test 1: Grundlagen (sauberer Scan)", 11, []),
        ]:
            found: scans.Scans = scans.get_scans(session, exam_id=listed[title])
            assert found.exam.status == "ingest"
            assert [upload.status for upload in found.uploads] == ["ready"]  # jobs have run
            assert len(found.copies) == copies
            assert [warning.code for warning in found.warnings] == warnings
    engine.dispose()
    assert not data_dir.lock_file.exists()  # released again


def test_rebuild_refuses_and_deletes_nothing_while_trace_runs(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    (tmp_path / "keep.txt").write_text(data="keep")
    running = DataDirLock(path=data_dir.lock_file, host="container")
    running.acquire()
    try:
        with pytest.raises(expected_exception=DataDirInUseError):
            rebuild(data_dir)
    finally:
        running.release()

    assert (tmp_path / "keep.txt").exists()
