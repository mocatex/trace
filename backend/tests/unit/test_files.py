"""Atomic writes and the scan files' clean-up (storage/)."""

import io
from pathlib import Path

import pytest

from trace_app.storage import scan_files
from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import FileTooLargeError, copy_atomic, write_atomic


def test_write_and_copy_leave_only_the_finished_file(tmp_path: Path) -> None:
    write_atomic(tmp_path / "a" / "one.bin", b"12345")
    written: int = copy_atomic(tmp_path / "a" / "two.bin", io.BytesIO(b"abc"), max_bytes=10)

    assert written == 3
    assert sorted(path.name for path in (tmp_path / "a").iterdir()) == ["one.bin", "two.bin"]
    assert (tmp_path / "a" / "one.bin").read_bytes() == b"12345"


def test_a_copy_that_is_too_large_keeps_nothing(tmp_path: Path) -> None:
    with pytest.raises(FileTooLargeError):
        copy_atomic(tmp_path / "big.bin", io.BytesIO(b"x" * 11), max_bytes=10)

    assert list(tmp_path.iterdir()) == []


def test_files_of_unknown_uploads_and_pages_are_removed(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    kept: list[Path] = [
        data_dir.scan_file(exam_id=1, upload_id=1),
        data_dir.page_image(exam_id=1, page_id=5),
        data_dir.page_thumbnail(exam_id=1, page_id=5),
    ]
    gone: list[Path] = [
        data_dir.scan_file(exam_id=1, upload_id=2),
        data_dir.page_image(exam_id=1, page_id=6),
        data_dir.page_thumbnail(exam_id=2, page_id=7),
        data_dir.pages / "1" / "5.webp.partial",
    ]
    for path in kept + gone:
        write_atomic(path, b"x")

    removed: int = scan_files.remove_unused(data_dir, upload_ids={1}, page_ids={5})

    assert removed == len(gone)
    assert all(path.exists() for path in kept)
    assert not any(path.exists() for path in gone)
