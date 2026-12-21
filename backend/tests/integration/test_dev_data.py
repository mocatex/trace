from pathlib import Path

import pytest

from trace_app.dev_data import rebuild
from trace_app.storage.data_dir import DataDir
from trace_app.storage.lock import DataDirInUseError, DataDirLock


def test_rebuild_replaces_everything_with_a_fresh_database(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    (tmp_path / "scans").mkdir()
    (tmp_path / "scans" / "old.pdf").write_text("old")
    data_dir.database.write_text("not a database")

    revision = rebuild(data_dir)

    assert revision is not None
    assert not (tmp_path / "scans").exists()
    assert not data_dir.lock_file.exists()  # released again


def test_rebuild_refuses_and_deletes_nothing_while_trace_runs(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    (tmp_path / "keep.txt").write_text("keep")
    running = DataDirLock(path=data_dir.lock_file, host="container")
    running.acquire()
    try:
        with pytest.raises(DataDirInUseError):
            rebuild(data_dir)
    finally:
        running.release()

    assert (tmp_path / "keep.txt").exists()
