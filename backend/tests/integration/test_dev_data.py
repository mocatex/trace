from pathlib import Path

import pytest
from sqlalchemy.engine.base import Engine
from sqlalchemy.orm import Session

from trace_app.db.engine import create_db_engine
from trace_app.dev_data import rebuild
from trace_app.services import classes, courses, exams, modules
from trace_app.storage.data_dir import DataDir
from trace_app.storage.lock import DataDirInUseError, DataDirLock


def test_rebuild_replaces_everything_with_a_fresh_database(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    (tmp_path / "scans").mkdir()
    (tmp_path / "scans" / "old.pdf").write_text(data="old")
    data_dir.database.write_text(data="not a database")

    revision: str | None = rebuild(data_dir)

    assert revision is not None
    assert not (tmp_path / "scans").exists()
    engine: Engine = create_db_engine(path=data_dir.database)
    with Session(bind=engine) as session:
        assert len(classes.list_classes(session)) == 3
        assert len(classes.list_classes(session, archived=True)) == 1
        assert len(modules.list_modules(session)) == 4
        assert len(courses.list_courses_of_class(session, class_id=1)) == 3
        statuses: dict[str, str] = {e.title: e.status for e in exams.list_exams(session)}
        assert statuses["Test 1: Grundlagen"] == "ingest"  # one exam past setup to look at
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
