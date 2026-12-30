"""launcher/: the helper that opens TRACE's folder, with a stand-in for `open`/`xdg-open`.
The Windows scripts (.ps1) can't run here."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

type Json = Any

LAUNCHER: Path = Path(__file__).resolve().parents[3] / "launcher"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="shell scripts")


class Computer:
    """A home folder of its own, and programs that only write down what they were given."""

    def __init__(self, root: Path) -> None:
        self.home: Path = root / "home folder"
        self.opened: Path = root / "opened"
        self.bin: Path = root / "bin"
        self.home.mkdir()
        self.bin.mkdir()
        for name in ("open", "xdg-open"):
            self.program(name, f'printf "%s" "$1" > "{self.opened}"')
        self.answers: Path = root / "answers"
        self.docker: Path = root / "docker-calls"
        self.program("docker", f'echo "$@" >> "{self.docker}"')
        # Dialogs (macOS) take their answers from a file, one line each.
        self.program("osascript", f'head -n 1 "{self.answers}"; sed -i.old 1d "{self.answers}"')
        for name in ("xdg-mime", "register", "curl", "sleep"):
            self.program(name, "exit 0")

    def program(self, name: str, line: str) -> None:
        path: Path = self.bin / name
        path.write_text(f"#!/bin/sh\n{line}\n")
        path.chmod(0o755)

    def run(
        self, script: Path, *arguments: str, answers: str = ""
    ) -> subprocess.CompletedProcess[str]:
        environment: dict[str, str] = {
            "HOME": str(self.home),
            "LANG": "en_US.UTF-8",
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "TRACE_LSREGISTER": str(self.bin / "register"),
        }
        return subprocess.run(
            ["/bin/sh", str(script), *arguments],
            env=environment,
            input=answers,
            capture_output=True,
            text=True,
            check=False,
        )

    def open_link(self, link: str) -> str | None:
        """The folder that opens; None if the link is refused."""
        self.opened.unlink(missing_ok=True)
        [script] = self.home.rglob("open-folder.sh")
        done = self.run(script, link)
        assert (done.returncode == 0) == self.opened.exists()
        return self.opened.read_text() if self.opened.exists() else None


@pytest.fixture
def computer(tmp_path: Path) -> Computer:
    return Computer(tmp_path)


def test_a_link_opens_the_data_folder_or_an_exams_scans(computer: Computer, tmp_path: Path) -> None:
    data: Path = tmp_path / 'My "exams"'
    (data / "scans" / "M319-INF23A-01").mkdir(parents=True)
    done = computer.run(LAUNCHER / "setup-link.sh", str(data))
    assert done.returncode == 0, done.stderr
    marker: Json = json.loads((data / "launcher.json").read_text())
    assert marker["path"] == str(data)
    other: Path = tmp_path / "data-dev"  # a second TRACE on the same computer
    computer.run(LAUNCHER / "setup-link.sh", str(other))

    link: str = f"trace://open/{marker['key']}"
    assert computer.open_link(link) == str(data)
    assert computer.open_link(f"{link}/") == str(data)
    exam: str = f"{link}/scans/M319-INF23A-01"
    assert computer.open_link(exam) == str(data / "scans" / "M319-INF23A-01")
    assert computer.open_link(f"{link}/scans/M319-INF23A-02") == str(data)  # no scans yet
    assert computer.open_link("trace://open") == str(other)  # the last one set up


@pytest.mark.parametrize(
    "link",
    [
        "trace://open/KEY/scans/../..",
        "trace://open/KEY/scans/M319/../../..",
        "trace://open/KEY/scans/",
        "trace://open/KEY/reports",
        "trace://open/KEY/scans/1;ls",
        "trace://open/KEY/scans/1\n2",
        "trace://open/../folders/last",
        "trace://open/last",
        "trace://open/123",
        "file:///etc",
        "",
    ],
)
def test_any_other_link_opens_nothing(computer: Computer, tmp_path: Path, link: str) -> None:
    computer.run(LAUNCHER / "setup-link.sh", str(tmp_path / "data"))
    key = str(json.loads((tmp_path / "data" / "launcher.json").read_text())["key"])
    assert computer.open_link(link.replace("KEY", key)) is None


def copy_of_trace(folder: Path) -> Path:
    project: Path = folder / "trace"
    shutil.copytree(LAUNCHER, project / "launcher")
    return project


def test_the_default_is_the_folder_of_real_exams(computer: Computer, tmp_path: Path) -> None:
    project: Path = copy_of_trace(tmp_path)
    computer.run(project / "launcher" / "setup-link.sh")
    assert computer.open_link("trace://open") == str(computer.home / "TRACE-data")

    (project / ".env").write_text("OTHER=1\nTRACE_DATA_PATH=~/Schule/TRACE\n")
    computer.run(project / "launcher" / "setup-link.sh")
    assert computer.open_link("trace://open") == str(computer.home / "Schule" / "TRACE")


# ---- start.sh ----


def start(
    computer: Computer, project: Path, choice: str | None = None
) -> subprocess.CompletedProcess[str]:
    """`choice`: another data folder than the suggested one, in the dialog or typed."""
    if sys.platform == "darwin":
        lines = ["Use TRACE-data"] if choice is None else ["Choose another folder", choice]
        computer.answers.write_text("\n".join(lines) + "\n")
        computer.program("defaults", "echo en_CH")  # the Mac's language
    return computer.run(project / "launcher" / "start.sh", answers=f"{choice or ''}\n")


def test_the_first_start_asks_for_the_folder_and_opens_trace(
    computer: Computer, tmp_path: Path
) -> None:
    project: Path = copy_of_trace(tmp_path)
    done = start(computer, project)
    assert done.returncode == 0, done.stderr
    data: Path = computer.home / "TRACE-data"
    env: str = (project / ".env").read_text()
    assert env == f"TRACE_GRADER_BACKEND=cli\n\nTRACE_DATA_PATH='{data}'\n"
    assert (data / "launcher.json").exists()
    assert "compose up -d --no-build" in computer.docker.read_text()
    assert computer.opened.read_text() == "http://localhost:8000"

    assert start(computer, project, choice="/elsewhere").returncode == 0  # not asked again
    assert (project / ".env").read_text() == env


def test_a_chosen_folder_with_other_files_gets_one_for_trace(
    computer: Computer, tmp_path: Path
) -> None:
    project: Path = copy_of_trace(tmp_path)
    (project / ".env").write_text("TRACE_LOG_LEVEL=DEBUG")  # kept, even without a line end
    chosen: Path = tmp_path / "It's my school"
    chosen.mkdir()
    (chosen / "notes.txt").touch()
    assert start(computer, project, choice=f"{chosen}/").returncode == 0
    lines: list[str] = (project / ".env").read_text().splitlines()
    assert lines == ["TRACE_LOG_LEVEL=DEBUG", f'TRACE_DATA_PATH="{chosen}/TRACE-data"']
    assert (chosen / "TRACE-data" / "launcher.json").exists()


def test_a_synced_folder_is_refused(computer: Computer, tmp_path: Path) -> None:
    project: Path = copy_of_trace(tmp_path)
    done = start(computer, project, choice=str(tmp_path / "OneDrive" / "Schule"))
    assert "synced to the cloud" in done.stdout
    assert not (tmp_path / "OneDrive").exists()
