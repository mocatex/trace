"""Makes sure only one TRACE uses a data directory at a time.

Two TRACE instances writing to the same database (e.g. one in Docker and one in Podman) could
damage it. The usual operating-system file locks don't help here: TRACE in a container runs in
a virtual machine, and its locks aren't visible on the Mac. So the running TRACE keeps a lock
file and touches it every few seconds (heartbeat). A lock file that hasn't been touched for a
while belongs to a TRACE that crashed, and is taken over.

It can also belong to one that only slept, with its computer. So a TRACE looks whose lock it is at
every heartbeat and, after a pause, before it writes again (`check`, db/engine.py): once another
TRACE has taken over, it writes nothing any more and stops.
"""

import contextlib
import logging
import os
import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar, Literal
from uuid import uuid4

from pydantic import BaseModel

from trace_app.start_errors import StartError

logger: logging.Logger = logging.getLogger(name=__name__)

HEARTBEAT_SECONDS = 10.0
STALE_AFTER_SECONDS = 60.0
SETTLE_SECONDS = 1.0
"""After a takeover: how long to wait before looking whether another TRACE did the same."""


class DataDirInUseError(StartError):
    code: ClassVar[str] = "data_folder_in_use"


class DataDirNotHeldError(RuntimeError):
    """This TRACE has lost the data directory to another one, or given it up while stopping:
    it mustn't write any more."""


class LockOwner(BaseModel):
    """What the lock file contains: who holds the lock."""

    token: str
    """Random per lock, so a TRACE knows its own lock file."""
    host: str
    """Computer name natively, container id in Docker/Podman."""
    pid: int
    started_at: datetime


class DataDirLock:
    def __init__(
        self,
        path: Path,
        *,
        host: str | None = None,
        pid: int | None = None,
        heartbeat_seconds: float = HEARTBEAT_SECONDS,
        stale_after_seconds: float = STALE_AFTER_SECONDS,
        settle_seconds: float = SETTLE_SECONDS,
        on_lost: Callable[[], object] | None = None,
    ) -> None:
        """`on_lost` is called once, from any thread, when another TRACE has taken over."""
        self._path: Path = path
        self._owner = LockOwner(
            token=uuid4().hex,
            host=host if host is not None else socket.gethostname(),
            pid=pid if pid is not None else os.getpid(),
            started_at=datetime.now(tz=UTC),
        )
        self._heartbeat_seconds: float = heartbeat_seconds
        self._stale_after_seconds: float = stale_after_seconds
        self._settle_seconds: float = settle_seconds
        self._on_lost: Callable[[], object] | None = on_lost
        self._state: Literal["new", "held", "lost", "released"] = "new"
        self._refreshing = threading.Lock()
        self._confirmed_at: float = 0
        """When the lock file was last seen to be ours. Clock time on purpose: it goes on while
        the computer sleeps, `time.monotonic` may not."""
        self._in_trouble: bool = False
        self._stop = threading.Event()
        self._heartbeat: threading.Thread | None = None

    def acquire(self) -> None:
        """Take the lock, or raise DataDirInUseError if another TRACE holds it."""
        if not self._try_create():
            self._take_over()
        self._confirmed_at = time.time()
        self._state = "held"
        self._stop.clear()
        self._heartbeat = threading.Thread(target=self._beat, name="data-dir-lock", daemon=True)
        self._heartbeat.start()

    def check(self) -> None:
        """Before every write: DataDirNotHeldError unless the data directory is still ours. Only
        looks at the lock file if the heartbeat is overdue, e.g. right after the computer woke
        up. A lock not taken yet doesn't count (the app exists before it starts)."""
        if (
            self._state == "held"
            and abs(time.time() - self._confirmed_at) > 2 * self._heartbeat_seconds
        ):
            self._refresh()
        if self._state in ("lost", "released"):
            raise DataDirNotHeldError(f"This TRACE doesn't hold the data folder ({self._state})")

    def release(self) -> None:
        """From now on `check` fails, then the lock file goes: whatever still runs can't write
        into the next TRACE's data."""
        self._stop.set()
        with self._refreshing:
            self._state = "released"
        if self._heartbeat is not None:
            self._heartbeat.join()
            self._heartbeat = None
        with contextlib.suppress(OSError):  # a lock left behind is taken over later
            if self._whose() == "ours":
                self._path.unlink(missing_ok=True)

    # ---- Taking it ----

    def _try_create(self) -> bool:
        """Create the lock file; False if it exists. Creating with O_EXCL is atomic."""
        try:
            fd: int = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode=0o644)
        except FileExistsError:
            return False
        with os.fdopen(fd, mode="w") as file:
            file.write(self._owner.model_dump_json(indent=2))
        return True

    def _take_over(self) -> None:
        """Replace a lock nobody holds any more. Another TRACE may do the same at this moment:
        only one of them may go on."""
        other: LockOwner | None = self._read_owner()
        if not self._is_stale(other):
            raise DataDirInUseError(_in_use_message(self._path, other))
        now: LockOwner | None = self._read_owner()
        if now != other:  # replaced since: it's another TRACE's new lock, not the old one
            raise DataDirInUseError(_in_use_message(self._path, now))
        logger.warning("Taking over a stale lock left by a TRACE that stopped: %s", self._path)
        self._path.unlink(missing_ok=True)
        if self._try_create():
            time.sleep(self._settle_seconds)
            if self._whose() == "ours":
                return
        raise DataDirInUseError(_in_use_message(self._path, self._read_owner()))

    def _is_stale(self, other: LockOwner | None) -> bool:
        try:
            age: float = time.time() - self._path.stat().st_mtime
        except FileNotFoundError:
            return True
        if age > self._stale_after_seconds:
            return True
        if other is None:  # unreadable: perhaps another TRACE is writing it just now
            return False
        # Same computer or container: stale if its process no longer runs. In a container the
        # new TRACE often has the same pid as the old one, which is then gone for sure.
        return other.host == self._owner.host and (
            other.pid == self._owner.pid or not _process_exists(other.pid)
        )

    # ---- Keeping it ----

    def _beat(self) -> None:
        while not self._stop.wait(timeout=self._heartbeat_seconds):
            self._refresh()

    def _refresh(self) -> None:
        """Touch the lock file if it's still ours. A disk error changes nothing: the next
        heartbeat tries again."""
        lost: bool = False
        with self._refreshing:
            if self._state != "held":
                return
            try:
                lost = not self._touch()
            except OSError, ValueError:
                if not self._in_trouble:  # once, not every few seconds
                    logger.warning("Can't refresh the lock %s; trying again", self._path)
                self._in_trouble = True
                return
            self._in_trouble = False
            if lost:
                self._state = "lost"
            else:
                self._confirmed_at = time.time()
        if lost:
            logger.error(
                "This TRACE has lost the data folder (%s): another one has taken over, perhaps "
                "while this computer slept, or the folder was gone for a while. It writes "
                "nothing any more",
                self._path.parent,
            )
            if self._on_lost is not None:
                self._on_lost()

    def _touch(self) -> bool:
        """False if the data directory isn't ours any more. OSError or ValueError if the lock
        file can't be read or touched."""
        match self._whose():
            case "ours":
                os.utime(self._path)
                return True
            case "missing":
                # Deleted by hand: write it again. But after a long pause, another TRACE may have
                # used the folder and stopped again; what this one still has open is then old.
                if time.time() - self._confirmed_at > self._stale_after_seconds:
                    return False
                self._try_create()
                return True
            case "another's":
                return False
            case "unreadable":
                raise ValueError("unreadable lock file")

    def _whose(self) -> Literal["ours", "another's", "missing", "unreadable"]:
        """OSError if the disk doesn't answer: that says nothing about whose it is."""
        try:
            owner = LockOwner.model_validate_json(json_data=self._path.read_text())
        except FileNotFoundError:
            return "missing"
        except ValueError:
            return "unreadable"
        return "ours" if owner.token == self._owner.token else "another's"

    def _read_owner(self) -> LockOwner | None:
        """None if the lock file is missing or unreadable (e.g. half-written by a crash)."""
        try:
            return LockOwner.model_validate_json(json_data=self._path.read_text())
        except OSError, ValueError:
            return None


def _process_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)  # signal 0 checks existence without doing anything
    except ProcessLookupError:
        return False
    except PermissionError:  # exists, but belongs to another user
        return True
    return True


def _in_use_message(path: Path, other: LockOwner | None) -> str:
    who = f" (host {other.host}, started {other.started_at:%Y-%m-%d %H:%M} UTC)" if other else ""
    return (
        f"Another TRACE is already using this data folder{who}. Stop it first. "
        f"If no other TRACE is running, the lock is released by itself within "
        f"{STALE_AFTER_SECONDS:.0f} seconds. Lock file: {path}"
    )
