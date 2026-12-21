import os
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from trace_app.storage.lock import DataDirInUseError, DataDirLock, LockOwner


def leftover_lock(path: Path, host: str, pid: int, age_seconds: float = 0) -> None:
    """A lock file as a TRACE leaves it behind when it crashes."""
    owner = LockOwner(token="old", host=host, pid=pid, started_at=datetime.now(tz=UTC))
    path.write_text(owner.model_dump_json())
    mtime = time.time() - age_seconds
    os.utime(path, (mtime, mtime))


def test_acquire_and_release(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    lock = DataDirLock(path)

    lock.acquire()
    assert LockOwner.model_validate_json(path.read_text()).pid == os.getpid()
    lock.release()

    assert not path.exists()


def test_a_second_trace_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    in_docker = DataDirLock(path, host="container")
    in_docker.acquire()
    try:
        with pytest.raises(DataDirInUseError, match="Another TRACE"):
            DataDirLock(path, host="mac").acquire()
    finally:
        in_docker.release()


def test_lock_without_heartbeat_is_taken_over(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    leftover_lock(path, host="container", pid=1, age_seconds=120)
    lock = DataDirLock(path, host="mac")

    lock.acquire()  # no error
    lock.release()


def test_fresh_lock_of_another_computer_is_respected(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    leftover_lock(path, host="container", pid=1, age_seconds=5)

    with pytest.raises(DataDirInUseError):
        DataDirLock(path, host="mac").acquire()


def test_same_container_after_a_crash_takes_over_at_once(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    leftover_lock(path, host="container", pid=1)  # pid 1 again after the restart
    lock = DataDirLock(path, host="container", pid=1)

    lock.acquire()
    lock.release()


def test_same_computer_with_a_finished_process_takes_over(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    leftover_lock(path, host="mac", pid=999_999_999)  # no such process
    lock = DataDirLock(path, host="mac")

    lock.acquire()
    lock.release()


def test_same_computer_with_a_running_process_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    leftover_lock(path, host="mac", pid=os.getppid())  # the process that started pytest

    with pytest.raises(DataDirInUseError):
        DataDirLock(path, host="mac").acquire()


def test_unreadable_lock_file_is_taken_over(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    path.write_text("{ half written")
    lock = DataDirLock(path)

    lock.acquire()
    lock.release()


def test_release_leaves_another_traces_lock_alone(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    lock = DataDirLock(path)
    lock.acquire()
    leftover_lock(path, host="other", pid=1)  # e.g. taken over while this one hung

    lock.release()

    assert path.exists()


def test_heartbeat_keeps_the_lock_fresh(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    lock = DataDirLock(path, heartbeat_seconds=0.02)
    lock.acquire()
    try:
        old = time.time() - 120
        os.utime(path, (old, old))
        time.sleep(0.2)

        assert time.time() - path.stat().st_mtime < 5
    finally:
        lock.release()
