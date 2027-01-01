"""Atomic writes and the scan files' clean-up (storage/)."""

import io
from pathlib import Path

import pytest

from trace_app.storage import layout, scan_files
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


def test_unknown_pages_and_half_files_are_removed(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    kept: list[Path] = [
        data_dir.scan_file("M319-01", "notes of the teacher.pdf"),
        data_dir.page_image(exam_id=1, page_id=5),
        data_dir.page_thumbnail(exam_id=1, page_id=5),
    ]
    gone: list[Path] = [
        data_dir.scans / "M319-01" / "Keller.pdf.partial",
        data_dir.page_image(exam_id=1, page_id=6),
        data_dir.page_thumbnail(exam_id=2, page_id=7),
        data_dir.pages / "1" / "5.webp.partial",
    ]
    for path in kept + gone:
        write_atomic(path, b"x")

    removed: int = scan_files.remove_unused(data_dir, page_ids={5})

    assert removed == len(gone)
    assert all(path.exists() for path in kept)
    assert not any(path.exists() for path in gone)


@pytest.mark.parametrize(
    ("original", "expected"),
    [
        ("Keller_Ben.pdf", "Keller_Ben.pdf"),
        ("Müller Anna.PDF", "Müller Anna.pdf"),
        ("Mu\u0308ller.pdf", "Müller.pdf"),  # as macOS may write it
        ("../../etc/passwd", "_.._etc_passwd.pdf"),
        ('a<b>:"c"?.pdf', "a_b_c_.pdf"),
        ("..pdf", "scan.pdf"),
        ("CON.pdf", "scan CON.pdf"),
        ("Klasse.pdf", "Klasse (3).pdf"),
    ],
)
def test_scans_keep_their_names_as_far_as_every_system_allows(original: str, expected: str) -> None:
    assert scan_files.free_name(original, taken={"klasse.pdf", "KLASSE (2).pdf"}) == expected


def test_long_names_are_cut_between_letters() -> None:
    name: str = scan_files.free_name("ü" * 200 + ".pdf", taken=())
    assert name == "ü" * 100 + ".pdf"


def test_an_old_data_folder_is_tidied_and_only_once(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    for name in ("pages/1/5.webp", "figures/a.png", "models/m/x.onnx", "db.sqlite.bak-0040"):
        write_atomic(tmp_path / name, name.encode())
    write_atomic(data_dir.pages / "1" / "6.webp", b"moved before a stop")
    for _ in range(2):
        layout.tidy(data_dir)
        assert data_dir.page_image(1, 5).read_bytes() == b"pages/1/5.webp"
        assert data_dir.page_image(1, 6).exists()
        assert (data_dir.backups / "db.sqlite.bak-0040").exists()
        assert {path.name for path in tmp_path.iterdir()} == {"internal", "backups"}
