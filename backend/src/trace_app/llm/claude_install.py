"""Downloads Claude Code, which TRACE's image doesn't contain: it isn't TRACE's to pass on, so
every TRACE gets it from Anthropic at its first start (and after an update that needs another
version).

The same source and checks as Anthropic's own installer (https://claude.ai/install.sh), but only
the one version TRACE was tested with (`CLAUDE_VERSION` in the Dockerfile). It goes into
<folder>/<version>/claude, which is on the image's PATH.
"""

import hashlib
import logging
import platform
import shutil
import sys
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from compression import zstd
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ValidationError

logger: logging.Logger = logging.getLogger(name=__name__)

SOURCE: Final[str] = "https://downloads.claude.ai/claude-code-releases"
RETRY_SECONDS: Final[float] = 60
_CHUNK: Final[int] = 1 << 20


class InstallError(Exception):
    """The download didn't work; the message says why."""


class _File(BaseModel):
    checksum: str
    size: int


class _Manifest(BaseModel):
    platforms: dict[str, _File]


InstallState = Literal["installed", "downloading", "failed"]


class ClaudeInstall:
    """`start` downloads in the background and tries again every minute until it works, e.g.
    once the computer is online."""

    def __init__(
        self,
        version: str,
        folder: Path,
        on_installed: Callable[[], object] = lambda: None,
        source: str = SOURCE,
    ) -> None:
        """`on_installed` is called when a download is done."""
        self.version: str = version
        self.folder: Path = folder
        self.state: InstallState = "installed" if self.program.is_file() else "downloading"
        self.progress: float = 0
        """The share downloaded: 0.45 is 45 %."""
        self.problem: str | None = None
        self._on_installed: Callable[[], object] = on_installed
        self._source: str = f"{source}/{version}"
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def program(self) -> Path:
        return self.folder / self.version / "claude"

    def start(self) -> None:
        if self.state == "installed":
            return
        self._thread = threading.Thread(target=self._run, name="claude-install", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.install()
            except InstallError as error:
                logger.warning("Claude Code couldn't be downloaded: %s", error)
                self._stop.wait(timeout=RETRY_SECONDS)
            else:
                self._on_installed()
                return

    def install(self) -> None:
        """Downloads it now, unless it's there. InstallError if that fails."""
        if self.program.is_file():
            self.state = "installed"
            return
        logger.info("Downloading Claude Code %s from Anthropic", self.version)
        self.state, self.progress = "downloading", 0
        partial: Path = self.folder / f"{self.version}.partial"
        try:
            self._download(partial)
            self.program.parent.mkdir(exist_ok=True)
            partial.replace(self.program)
            self._remove_other_versions()
        except (OSError, ValidationError, zstd.ZstdError) as error:
            self.problem = str(error)
            raise InstallError(self.problem) from error
        except InstallError as error:
            self.problem = str(error)
            raise
        finally:
            if not self.program.is_file():
                self.state = "failed"
                partial.unlink(missing_ok=True)
        self.state, self.problem = "installed", None
        logger.info("Claude Code %s is installed", self.version)

    def _download(self, target: Path) -> None:
        """Unpacks it while downloading. Both the download and the program are checked."""
        name: str = _platform()
        packed: _File = self._file("manifest.zst.json", name)
        program: _File = self._file("manifest.json", name)
        packed_digest, digest = hashlib.sha256(), hashlib.sha256()
        unpack = zstd.ZstdDecompressor()
        received: int = 0
        self.folder.mkdir(parents=True, exist_ok=True)
        with _open(f"{self._source}/{name}/claude.zst") as response, target.open("wb") as out:
            while chunk := response.read(_CHUNK):
                if self._stop.is_set():
                    raise InstallError("TRACE is stopping")
                packed_digest.update(chunk)
                unpacked: bytes = unpack.decompress(chunk)
                digest.update(unpacked)
                out.write(unpacked)
                received += len(chunk)
                self.progress = min(received / packed.size, 1)
        if packed_digest.hexdigest() != packed.checksum or digest.hexdigest() != program.checksum:
            raise InstallError("The download is broken (wrong checksum)")
        target.chmod(0o755)

    def _file(self, manifest: str, name: str) -> _File:
        with _open(f"{self._source}/{manifest}") as response:
            files: dict[str, _File] = _Manifest.model_validate_json(response.read()).platforms
        if name not in files:
            raise InstallError(f"There is no Claude Code {self.version} for {name}")
        return files[name]

    def _remove_other_versions(self) -> None:
        for other in self.folder.iterdir():
            if other.is_dir() and other != self.program.parent:
                shutil.rmtree(other, ignore_errors=True)


def _open(url: str):  # noqa: ANN202  # what urlopen returns isn't a public type
    return urllib.request.urlopen(url, timeout=30)


def _platform() -> str:
    machine: str = platform.machine().lower()
    return f"linux-{'arm64' if machine in {'arm64', 'aarch64'} else 'x64'}"


def main() -> None:
    """For scripts/contract-test.sh, which doesn't start TRACE."""
    from trace_app.config import Settings

    settings = Settings()
    if settings.claude_version is None or settings.claude_dir is None:
        sys.exit("Claude Code is only installed in TRACE's container")
    try:
        ClaudeInstall(settings.claude_version, settings.claude_dir).install()
    except InstallError as error:
        sys.exit(f"Claude Code couldn't be downloaded: {error}")


if __name__ == "__main__":
    main()
