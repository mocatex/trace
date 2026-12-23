"""The files of uploads: the PDFs as uploaded and their rendered pages. Found only by the ids
of their database rows, never by a path from the browser."""

import re
from collections.abc import Collection, Iterable
from pathlib import Path

from trace_app.storage.data_dir import DataDir

_SCAN: re.Pattern[str] = re.compile(pattern=r"(\d+)\.pdf")
_PAGE: re.Pattern[str] = re.compile(pattern=r"(\d+)(?:\.thumb)?\.webp")


def remove_upload(data_dir: DataDir, exam_id: int, upload_id: int, page_ids: Iterable[int]) -> None:
    """Delete an upload's PDF and its rendered pages (what isn't there is skipped)."""
    data_dir.scan_file(exam_id, upload_id).unlink(missing_ok=True)
    for page_id in page_ids:
        data_dir.page_image(exam_id, page_id).unlink(missing_ok=True)
        data_dir.page_thumbnail(exam_id, page_id).unlink(missing_ok=True)


def remove_unused(data_dir: DataDir, upload_ids: Collection[int], page_ids: Collection[int]) -> int:
    """Delete the files no upload or page has any more, e.g. after TRACE stopped between
    deleting an upload and deleting its files, and leftovers of interrupted saves. Returns how
    many files were deleted. Only at startup, while no job writes."""
    removed: int = 0
    for folder, pattern, used in (
        (data_dir.scans, _SCAN, upload_ids),
        (data_dir.pages, _PAGE, page_ids),
    ):
        for path in _files(folder):
            match: re.Match[str] | None = pattern.fullmatch(string=path.name)
            if match is None or int(match.group(1)) not in used:
                path.unlink()
                removed += 1
    return removed


def _files(folder: Path) -> list[Path]:
    """The files in the exam folders of `folder`. Empty folders are removed on the way."""
    if not folder.is_dir():
        return []
    files: list[Path] = []
    for exam_folder in list(folder.iterdir()):
        if not exam_folder.is_dir():
            continue
        found: list[Path] = [path for path in exam_folder.iterdir() if path.is_file()]
        if not found:
            exam_folder.rmdir()
        files.extend(found)
    return files
