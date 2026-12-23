"""Figure pictures on disk: written once, named by their content, removed when unused."""

import hashlib
import re
from collections.abc import Collection
from pathlib import Path

from trace_app.domain.figures import EXTENSIONS
from trace_app.storage.data_dir import DataDir

_FILE_NAME: re.Pattern[str] = re.compile(pattern=r"([0-9a-f]{64})\.([a-z]+)")


def store(data_dir: DataDir, data: bytes, extension: str) -> str:
    """Save the picture (unless the same one is there already) and return its SHA-256."""
    sha256: str = hashlib.sha256(data).hexdigest()
    path: Path = data_dir.figure_file(sha256, extension)
    if not path.exists():
        data_dir.figures.mkdir(parents=True, exist_ok=True)
        partial: Path = path.with_name(name=f"{path.name}.partial")
        partial.write_bytes(data)
        partial.replace(target=path)  # all at once: never half a picture under its name
    return sha256


def find(data_dir: DataDir, file_name: str) -> Path | None:
    """The file for an address like "<sha256>.png"; None for anything else, so no other file
    of the data directory can be asked for."""
    match: re.Match[str] | None = _FILE_NAME.fullmatch(string=file_name)
    if match is None or match.group(2) not in EXTENSIONS:
        return None
    path: Path = data_dir.figure_file(sha256=match.group(1), extension=match.group(2))
    return path if path.is_file() else None


def remove_unused(data_dir: DataDir, used: Collection[str]) -> int:
    """Delete the pictures whose SHA-256 is not in `used` (and leftovers of interrupted
    saves). Returns how many files were deleted."""
    if not data_dir.figures.is_dir():
        return 0
    removed: int = 0
    for path in data_dir.figures.iterdir():
        match: re.Match[str] | None = _FILE_NAME.fullmatch(string=path.name)
        if path.is_file() and (match is None or match.group(1) not in used):
            path.unlink()
            removed += 1
    return removed
