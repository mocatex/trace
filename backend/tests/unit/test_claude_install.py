"""The download of Claude Code, from a folder that stands in for Anthropic's server."""

import hashlib
import json
from compression import zstd
from pathlib import Path

import pytest

from trace_app.llm import claude_install
from trace_app.llm.claude_cli import ClaudeCli, Ran
from trace_app.llm.claude_code_provider import ClaudeCodeProvider
from trace_app.llm.claude_install import ClaudeInstall, InstallError
from trace_app.llm.provider import Connection, ProviderSettings

PROGRAM: bytes = b"#!/bin/sh\necho '2.1.358 (Claude Code)'\n" * 1000


def server(folder: Path, checksum: str | None = None) -> str:
    """Has version 2.1.358 for both kinds of processors."""
    packed: bytes = zstd.compress(PROGRAM)
    version: Path = folder / "2.1.358"
    names: list[str] = ["linux-x64", "linux-arm64"]
    for name in names:
        (version / name).mkdir(parents=True)
        (version / name / "claude.zst").write_bytes(packed)
    for manifest, content in (("manifest.json", PROGRAM), ("manifest.zst.json", packed)):
        file = {"checksum": hashlib.sha256(content).hexdigest(), "size": len(content)}
        if checksum is not None:
            file["checksum"] = checksum
        (version / manifest).write_text(json.dumps({"platforms": dict.fromkeys(names, file)}))
    return folder.as_uri()


def test_it_installs_the_pinned_version_and_removes_the_one_before(tmp_path: Path) -> None:
    source: str = server(tmp_path / "server")
    folder: Path = tmp_path / "claude-code"
    (folder / "2.1.300").mkdir(parents=True)
    install = ClaudeInstall("2.1.358", folder, source=source)
    assert install.state == "downloading"

    install.install()
    assert install.program.read_bytes() == PROGRAM
    assert install.program.stat().st_mode & 0o111  # can be run
    assert (install.state, install.progress) == ("installed", 1)
    assert [path.name for path in folder.iterdir()] == ["2.1.358"]
    assert ClaudeInstall("2.1.358", folder, source="file:///nowhere").state == "installed"


def test_a_broken_download_is_not_kept(tmp_path: Path) -> None:
    folder: Path = tmp_path / "claude-code"
    install = ClaudeInstall(
        "2.1.358", folder, source=server(tmp_path / "server", checksum="0" * 64)
    )
    with pytest.raises(InstallError, match="wrong checksum"):
        install.install()
    assert install.state == "failed"
    assert list(folder.iterdir()) == []


def test_in_the_background_it_tries_again_until_it_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done: list[str] = []
    install = ClaudeInstall(
        "2.1.358",
        tmp_path / "claude-code",
        on_installed=lambda: done.append("installed"),
        source=(tmp_path / "server").as_uri(),
    )
    monkeypatch.setattr(claude_install, "RETRY_SECONDS", 0.01)
    install.start()
    while install.state != "failed":  # the server isn't there yet
        pass
    server(tmp_path / "server")
    assert install._thread is not None
    install._thread.join(timeout=10)
    assert (install.state, install.problem, done) == ("installed", None, ["installed"])


def test_settings_say_how_far_the_download_is(tmp_path: Path) -> None:
    def missing(*_: object) -> Ran:
        raise FileNotFoundError("claude")

    install = ClaudeInstall("2.1.358", tmp_path)
    provider = ClaudeCodeProvider(ClaudeCli("2.1.358", run=missing), install=install)

    def connection() -> Connection:
        return provider.connection(ProviderSettings())

    install.progress = 0.456
    assert (connection().trouble, connection().trouble_detail) == ("downloading", "46 %")
    install.state, install.problem = "failed", "no internet"
    assert (connection().trouble, connection().trouble_detail) == ("download_failed", "no internet")
    install.state = "installed"  # and still it doesn't run
    assert (connection().trouble, connection().trouble_detail) == ("missing", None)
