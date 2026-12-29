"""Moving an exam's files to the trash and back (services/trash.py).

In the trash: `trash/<folder>/<exam code>/` with `scans`, `pages`, `reports` and `imports`.
Figure pictures stay where they are: exams share them (storage/figure_files.py). What isn't
there is skipped, so a move that was interrupted can simply run again.
"""

import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path

from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import remove_folder


@dataclass(frozen=True)
class ExamFiles:
    """What the names of an exam's folders are made from."""

    exam_id: int
    exam_code: str
    import_ids: tuple[int, ...]


def free_folder(data_dir: DataDir, name: str, taken: Collection[str]) -> str:
    """`name`, or "<name>-2", … if another deletion (`taken`) or a folder there has it."""
    name = re.sub(r"[^\w.-]+", "-", name).strip("-.") or "trash"
    used: set[str] = {folder.casefold() for folder in taken}
    number: int = 1
    while True:
        folder: str = f"{name}-{number}" if number > 1 else name
        if folder.casefold() not in used and not (data_dir.trash / folder).exists():
            return folder
        number += 1


def to_trash(data_dir: DataDir, folder: str, exam: ExamFiles) -> None:
    for place, in_trash in _places(data_dir, folder, exam):
        _move(place, in_trash)


def from_trash(data_dir: DataDir, folder: str, exam: ExamFiles) -> None:
    for place, in_trash in _places(data_dir, folder, exam):
        _move(in_trash, place)


def delete(data_dir: DataDir, exam: ExamFiles) -> None:
    """What a move to the trash left in its old place (usually nothing)."""
    for place, _ in _places(data_dir, "", exam):
        remove_folder(place)


def delete_folder(data_dir: DataDir, folder: str) -> None:
    """A deletion's folder, once its files are back or gone for good."""
    remove_folder(data_dir.trash / folder)


def _places(data_dir: DataDir, folder: str, exam: ExamFiles) -> list[tuple[Path, Path]]:
    """Each folder of the exam, and where it is in the trash."""
    trash: Path = data_dir.trash / folder / exam.exam_code
    return [
        (data_dir.scans / str(exam.exam_id), trash / "scans"),
        (data_dir.pages / str(exam.exam_id), trash / "pages"),
        (data_dir.reports_of(exam.exam_code), trash / "reports"),
        *((data_dir.import_folder(id_), trash / "imports" / str(id_)) for id_ in exam.import_ids),
    ]


def _move(source: Path, target: Path) -> None:
    """The folder with everything in it. If the target exists, its files are added to it."""
    if not source.is_dir():
        return
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)  # at once, whatever its size: both are in the data directory
        return
    for path in list(source.iterdir()):
        if path.is_dir():
            _move(path, target / path.name)
        else:
            path.replace(target / path.name)
    source.rmdir()
