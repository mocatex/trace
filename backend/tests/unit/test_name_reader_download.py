"""Downloading the name reader's model: once, every file checked against its checksum."""

import hashlib
import io
import urllib.error
from pathlib import Path
from typing import Self, override

import pytest

from trace_app.ingestion import name_reader
from trace_app.ingestion.name_reader import ModelFile, ReaderUnavailableError

CONTENT: dict[str, bytes] = {"onnx/encoder.onnx": b"encoder" * 100, "tokenizer.json": b"{}"}


class Response(io.BytesIO):
    @override
    def __enter__(self) -> Self:
        return self


@pytest.fixture
def files(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Two small model files instead of the real ones; returns the URLs asked for."""
    monkeypatch.setattr(
        name_reader,
        "FILES",
        tuple(
            ModelFile(path=path, sha256=hashlib.sha256(data).hexdigest(), size=len(data))
            for path, data in CONTENT.items()
        ),
    )
    asked: list[str] = []

    def urlopen(url: str, timeout: float) -> Response:
        asked.append(url)
        return Response(CONTENT[url.split(f"/{name_reader.REVISION}/")[1]])

    monkeypatch.setattr(name_reader.urllib.request, "urlopen", urlopen)
    return asked


def test_the_files_are_downloaded_from_the_fixed_revision(files: list[str], tmp_path: Path) -> None:
    assert not name_reader.installed(tmp_path)
    name_reader.download(tmp_path)
    assert name_reader.installed(tmp_path)
    assert (tmp_path / "onnx/encoder.onnx").read_bytes() == CONTENT["onnx/encoder.onnx"]
    assert files == [
        f"https://huggingface.co/{name_reader.REPOSITORY}/resolve/{name_reader.REVISION}/{path}"
        for path in CONTENT
    ]
    assert not list(tmp_path.rglob("*.part"))


def test_files_already_there_are_not_downloaded_again(files: list[str], tmp_path: Path) -> None:
    (tmp_path / "tokenizer.json").write_bytes(CONTENT["tokenizer.json"])
    name_reader.download(tmp_path)
    assert len(files) == 1
    name_reader.download(tmp_path)
    assert len(files) == 1


def test_a_file_that_came_broken_is_not_kept(
    files: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(CONTENT, "tokenizer.json", b"{} tampered")
    with pytest.raises(ReaderUnavailableError, match=r"tokenizer\.json came broken"):
        name_reader.download(tmp_path)
    assert not (tmp_path / "tokenizer.json").exists()
    assert not list(tmp_path.rglob("*.part"))
    assert not name_reader.installed(tmp_path)


def test_without_internet_nothing_is_kept(
    files: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def offline(url: str, timeout: float) -> Response:
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(name_reader.urllib.request, "urlopen", offline)
    with pytest.raises(ReaderUnavailableError, match="no route to host"):
        name_reader.download(tmp_path)
    assert not list(tmp_path.rglob("*.*"))


def test_the_real_files_are_about_88_mb() -> None:
    assert pytest.approx(88_000_000, rel=0.01) == name_reader.DOWNLOAD_SIZE
