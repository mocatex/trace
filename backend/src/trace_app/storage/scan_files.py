"""The files of uploads: the PDFs as uploaded and their rendered pages.

The PDFs keep their names, as the teacher sees them in Finder: scans/<exam code>/Keller_Ben.pdf.
TRACE makes a safe name once (`free_name`) and stores it with the upload, so no path ever comes
from the browser. The pages are found by the ids of their database rows.
"""

import re
import unicodedata
from collections.abc import Collection, Iterable
from pathlib import Path

from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import PARTIAL_SUFFIX, remove_folder

_PAGE: re.Pattern[str] = re.compile(pattern=r"(\d+)(?:\.thumb)?\.webp")
_NOT_IN_NAMES: re.Pattern[str] = re.compile(pattern=r'[<>:"/\\|?*\x00-\x1f\x7f]+')
"""Windows doesn't allow these."""
_DEVICES: re.Pattern[str] = re.compile(
    pattern=r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", flags=re.IGNORECASE
)
"""Names that mean a device on Windows, whatever comes after a dot."""
_MAX_BYTES: int = 200
_BY_THE_SYSTEM: frozenset[str] = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})


def free_name(original: str, taken: Collection[str]) -> str:
    """The upload's name as a file name every system allows; "Keller (2).pdf" if one of `taken`
    has it already (upper and lower case count as the same, as on Mac and Windows)."""
    name: str = unicodedata.normalize("NFC", original)
    name = _NOT_IN_NAMES.sub("_", re.sub(r"\.pdf$", "", name, flags=re.IGNORECASE))
    name = name.encode(errors="ignore")[:_MAX_BYTES].decode(errors="ignore").strip(" .")
    if not name or _DEVICES.fullmatch(name):
        name = f"scan {name}".strip()
    used: set[str] = {unicodedata.normalize("NFC", other).casefold() for other in taken}
    number: int = 1
    while True:
        found: str = f"{name} ({number}).pdf" if number > 1 else f"{name}.pdf"
        if found.casefold() not in used:
            return found
        number += 1


def names_in(folder: Path) -> set[str]:
    return {path.name for path in folder.iterdir()} if folder.is_dir() else set()


def remove_scan(path: Path) -> None:
    """Delete an upload's PDF, and the exam's folder with the last one."""
    path.unlink(missing_ok=True)
    remove_if_empty(path.parent)


def remove_if_empty(folder: Path) -> None:
    """Also if only the hidden files are left that Finder and Explorer make by themselves."""
    if folder.is_dir() and names_in(folder) <= _BY_THE_SYSTEM:
        remove_folder(folder)


def remove_pages(data_dir: DataDir, exam_id: int, page_ids: Iterable[int]) -> None:
    """Delete rendered pages (what isn't there is skipped)."""
    for page_id in page_ids:
        data_dir.page_image(exam_id, page_id).unlink(missing_ok=True)
        data_dir.page_thumbnail(exam_id, page_id).unlink(missing_ok=True)


def remove_unused(data_dir: DataDir, page_ids: Collection[int]) -> int:
    """Delete the pages no upload has any more, e.g. after TRACE stopped between deleting an
    upload and deleting its files, and leftovers of interrupted saves. Other PDFs in the scan
    folders stay: the teacher may have put them there. Returns how many files were deleted.
    Only at startup, while no job writes."""
    unused: list[Path] = [p for p in _files(data_dir.scans) if p.suffix == PARTIAL_SUFFIX]
    for path in _files(data_dir.pages):
        match: re.Match[str] | None = _PAGE.fullmatch(string=path.name)
        if match is None or int(match.group(1)) not in page_ids:
            unused.append(path)
    for path in unused:
        path.unlink()
    return len(unused)


def _files(folder: Path) -> list[Path]:
    """The files in the exam folders of `folder`. Empty folders are removed on the way."""
    if not folder.is_dir():
        return []
    files: list[Path] = []
    for exam_folder in list(folder.iterdir()):
        if not exam_folder.is_dir():
            continue
        remove_if_empty(exam_folder)
        if exam_folder.exists():
            files.extend(path for path in exam_folder.iterdir() if path.is_file())
    return files
