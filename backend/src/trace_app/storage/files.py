"""Writing files so that a crash or power cut never leaves half a file under its real name.

The data goes to "<name>.partial" first, is flushed to the disk (fsync), and only then gets its
real name in one step. A leftover ".partial" file is harmless; the startup clean-up removes it.
"""

import os
import shutil
from pathlib import Path
from typing import BinaryIO

PARTIAL_SUFFIX = ".partial"
_CHUNK: int = 1024 * 1024


class FileTooLargeError(Exception):
    """The file is larger than the allowed size; nothing was kept."""


def write_atomic(path: Path, data: bytes) -> None:
    """Write `data` to `path` (its folder is created if needed)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial: Path = partial_path(path)
    with partial.open(mode="wb") as file:
        file.write(data)
        _flush(file)
    _rename(partial, path)


def copy_atomic(path: Path, source: BinaryIO, max_bytes: int) -> int:
    """Copy `source` to `path` in chunks (never all in memory) and return the bytes written.
    More than `max_bytes`: FileTooLargeError, and nothing is kept."""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial: Path = partial_path(path)
    written: int = 0
    try:
        with partial.open(mode="wb") as file:
            while chunk := source.read(_CHUNK):
                written += len(chunk)
                if written > max_bytes:
                    raise FileTooLargeError(f"larger than {max_bytes // (1024 * 1024)} MB")
                file.write(chunk)
            _flush(file)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    _rename(partial, path)
    return written


def remove_folder(path: Path) -> None:
    """Delete a folder with everything in it; nothing happens if it isn't there."""
    shutil.rmtree(path, ignore_errors=True)


def move_folder(source: Path, target: Path) -> None:
    """The folder with everything in it. If the target exists, its files are added to it;
    nothing happens if the source isn't there, so an interrupted move can simply run again."""
    if not source.is_dir():
        return
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)  # at once, whatever its size: both are in the data directory
        return
    for path in list(source.iterdir()):
        if path.is_dir():
            move_folder(path, target / path.name)
        else:
            path.replace(target / path.name)
    source.rmdir()


def partial_path(path: Path) -> Path:
    """The file's name while it's being written."""
    return path.with_name(name=f"{path.name}{PARTIAL_SUFFIX}")


def flush_and_rename(partial: Path, path: Path) -> None:
    """For a file another program wrote, e.g. SQLite."""
    with partial.open(mode="rb+") as file:
        _flush(file)
    _rename(partial, path)


def _flush(file: BinaryIO) -> None:
    file.flush()
    os.fsync(file.fileno())  # on the disk, not only in the system's cache


def _rename(partial: Path, path: Path) -> None:
    partial.replace(target=path)  # all at once: the old file or the new one, never half
    # The new name itself must reach the disk too: flush the folder (not possible on Windows).
    if os.name == "posix":
        folder: int = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
