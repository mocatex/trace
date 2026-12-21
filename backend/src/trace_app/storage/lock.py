"""Makes sure only one TRACE uses a data directory at a time.

Two TRACE instances writing to the same database (e.g. one in Docker and one in Podman) could
damage it. The usual operating-system file locks don't help here: TRACE in a container runs in
a virtual machine, and its locks aren't visible on the Mac. So the running TRACE keeps a lock
file and touches it every few seconds (heartbeat). A lock file that hasn't been touched for a
while belongs to a TRACE that crashed, and is taken over.
"""

import logging
import os
import socket
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel

logger: logging.Logger = logging.getLogger(name=__name__)

HEARTBEAT_SECONDS = 10.0
STALE_AFTER_SECONDS = 60.0


class DataDirInUseError(RuntimeError):
    pass


class LockOwner(BaseModel):
    """What the lock file contains: who holds the lock."""

    token: str
    """Random per lock, so a TRACE only ever deletes its own lock file."""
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
    ) -> None:
        self._path: Path = path
        self._owner = LockOwner(
            token=uuid4().hex,
            host=host if host is not None else socket.gethostname(),
            pid=pid if pid is not None else os.getpid(),
            started_at=datetime.now(tz=UTC),
        )
        self._heartbeat_seconds: float = heartbeat_seconds
        self._stale_after_seconds: float = stale_after_seconds
        self._stop = threading.Event()
        self._heartbeat: threading.Thread | None = None

    def acquire(self) -> None:
        """Take the lock, or raise DataDirInUseError if another TRACE holds it."""
        if not self._try_create():
            other: LockOwner | None = self._read_owner()
            if not self._is_stale(other):
                raise DataDirInUseError(_in_use_message(self._path, other))
            logger.warning("Taking over a stale lock left by a TRACE that stopped: %s", self._path)
            self._path.unlink(missing_ok=True)
            if not self._try_create():  # another TRACE took it in the same moment
                raise DataDirInUseError(_in_use_message(self._path, self._read_owner()))
        self._stop.clear()
        self._heartbeat = threading.Thread(target=self._beat, name="data-dir-lock", daemon=True)
        self._heartbeat.start()

    def release(self) -> None:
        self._stop.set()
        if self._heartbeat is not None:
            self._heartbeat.join()
            self._heartbeat = None
        owner = self._read_owner()
        if owner is not None and owner.token == self._owner.token:
            self._path.unlink(missing_ok=True)

    def _try_create(self) -> bool:
        """Create the lock file; False if it exists. Creating with O_EXCL is atomic."""
        try:
            fd: int = os.open(self._path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode=0o644)
        except FileExistsError:
            return False
        with os.fdopen(fd, mode="w") as file:
            file.write(self._owner.model_dump_json(indent=2))
        return True

    def _read_owner(self) -> LockOwner | None:
        """None if the lock file is missing or unreadable (e.g. half-written by a crash)."""
        try:
            return LockOwner.model_validate_json(json_data=self._path.read_text())
        except OSError, ValueError:
            return None

    def _is_stale(self, other: LockOwner | None) -> bool:
        try:
            age: float = time.time() - self._path.stat().st_mtime
        except FileNotFoundError:
            return True
        if other is None or age > self._stale_after_seconds:
            return True
        # Same computer or container: stale if its process no longer runs. In a container the
        # new TRACE often has the same pid as the old one, which is then gone for sure.
        return other.host == self._owner.host and (
            other.pid == self._owner.pid or not _process_exists(other.pid)
        )

    def _beat(self) -> None:
        while not self._stop.wait(timeout=self._heartbeat_seconds):
            try:
                os.utime(self._path)
            except FileNotFoundError:  # deleted by hand: write it again
                self._try_create()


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
