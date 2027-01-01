import errno
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import override

import pytest

from trace_app.storage.lock import (
    DataDirInUseError,
    DataDirLock,
    DataDirNotHeldError,
    LockOwner,
)


def leftover_lock(path: Path, host: str, pid: int, age_seconds: float = 0) -> None:
    """A lock file as a TRACE leaves it behind when it crashes."""
    owner = LockOwner(token="old", host=host, pid=pid, started_at=datetime.now(tz=UTC))
    path.write_text(owner.model_dump_json())
    mtime = time.time() - age_seconds
    os.utime(path, (mtime, mtime))


def sleep_for(path: Path, seconds: float) -> None:
    """The lock file as if its TRACE hadn't touched it for that long."""
    mtime = time.time() - seconds
    os.utime(path, (mtime, mtime))


def wait_until(condition: Callable[[], bool]) -> None:
    end = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < end, "it never happened"
        time.sleep(0.005)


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
    lock = DataDirLock(path, host="mac", settle_seconds=0)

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
    lock = DataDirLock(path, host="container", pid=1, settle_seconds=0)

    lock.acquire()
    lock.release()


def test_same_computer_with_a_finished_process_takes_over(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    leftover_lock(path, host="mac", pid=999_999_999)  # no such process
    lock = DataDirLock(path, host="mac", settle_seconds=0)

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
    with pytest.raises(DataDirInUseError):  # another TRACE may be writing it just now
        DataDirLock(path, settle_seconds=0).acquire()

    sleep_for(path, seconds=120)
    lock = DataDirLock(path, settle_seconds=0)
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


def test_a_trace_that_slept_notices_the_takeover(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    lost: list[str] = []
    slept = DataDirLock(path, host="a", heartbeat_seconds=0.02, on_lost=lambda: lost.append("a"))
    slept.acquire()
    slept.check()
    leftover_lock(path, host="b", pid=1)  # taken over meanwhile

    wait_until(lambda: lost != [])
    with pytest.raises(DataDirNotHeldError):
        slept.check()
    sleep_for(path, seconds=120)
    time.sleep(0.1)
    assert lost == ["a"]  # said once
    assert time.time() - path.stat().st_mtime > 60  # and the other's lock isn't kept alive
    slept.release()
    assert path.exists()


def test_after_waking_up_it_looks_before_it_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not only at the next heartbeat, which can be seconds away."""
    path = tmp_path / "trace.lock"
    slept = DataDirLock(path, host="a")
    slept.acquire()
    leftover_lock(path, host="b", pid=1)
    slept.check()  # the lock was seen a moment ago: not looked at again

    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 3600)
    with pytest.raises(DataDirNotHeldError):
        slept.check()
    slept.release()


def test_after_a_sleep_without_a_takeover_it_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = DataDirLock(tmp_path / "trace.lock")
    lock.acquire()
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 3600)
    lock.check()
    lock.release()


def test_a_lock_deleted_by_hand_is_written_again(tmp_path: Path) -> None:
    path = tmp_path / "trace.lock"
    lock = DataDirLock(path, heartbeat_seconds=0.02)
    lock.acquire()
    path.unlink()
    wait_until(path.exists)
    lock.check()
    lock.release()


def test_a_lock_missing_after_a_sleep_counts_as_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another TRACE may have used the folder meanwhile and stopped again."""
    path = tmp_path / "trace.lock"
    lock = DataDirLock(path)
    lock.acquire()
    path.unlink()
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now + 3600)
    with pytest.raises(DataDirNotHeldError):
        lock.check()
    lock.release()


def test_nothing_is_written_after_the_release(tmp_path: Path) -> None:
    lock = DataDirLock(tmp_path / "trace.lock")
    lock.check()  # not taken yet: the app exists before it starts
    lock.acquire()
    lock.release()
    with pytest.raises(DataDirNotHeldError):
        lock.check()
    lock.acquire()  # the same app started again
    lock.check()
    lock.release()


def test_a_disk_error_doesnt_end_the_heartbeat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "trace.lock"
    lock = DataDirLock(path, heartbeat_seconds=0.02)
    lock.acquire()
    real = Path.read_text
    failed: list[Path] = []

    def read_text(self: Path) -> str:
        if self == path and len(failed) < 3:
            failed.append(self)
            raise OSError(errno.EIO, "Input/output error")
        return real(self)

    monkeypatch.setattr(Path, "read_text", read_text)
    sleep_for(path, seconds=30)
    wait_until(lambda: time.time() - path.stat().st_mtime < 5)
    assert len(failed) == 3
    lock.check()
    lock.release()


def test_of_two_takeovers_the_slower_one_gives_up(tmp_path: Path) -> None:
    """Both found the lock stale; the first one has replaced it since."""
    path = tmp_path / "trace.lock"
    leftover_lock(path, host="old", pid=1, age_seconds=120)
    fast = DataDirLock(path, host="fast", settle_seconds=0)

    class Slow(DataDirLock):
        @override
        def _is_stale(self, other: LockOwner | None) -> bool:
            stale: bool = super()._is_stale(other)
            fast.acquire()
            return stale

    with pytest.raises(DataDirInUseError, match="host fast"):
        Slow(path, host="slow", settle_seconds=0).acquire()
    fast.check()
    fast.release()
    assert not path.exists()


def test_of_two_takeovers_at_the_same_moment_only_one_goes_on(tmp_path: Path) -> None:
    """The other one removed this TRACE's new lock, thinking it was the old one."""
    path = tmp_path / "trace.lock"
    leftover_lock(path, host="old", pid=1, age_seconds=120)
    first = DataDirLock(path, host="first", settle_seconds=0.3)

    def replace() -> None:
        wait_until(lambda: '"first"' in path.read_text() if path.exists() else False)
        path.unlink()
        leftover_lock(path, host="second", pid=1)

    second = threading.Thread(target=replace)
    second.start()
    with pytest.raises(DataDirInUseError, match="host second"):
        first.acquire()
    second.join()
    assert path.exists()
