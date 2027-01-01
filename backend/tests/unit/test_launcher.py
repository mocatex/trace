"""launcher/: starting and updating TRACE, and the helper for trace:// links, with stand-ins for
`docker`, `open` and `xdg-open`.
The Windows scripts (.ps1) can't run here."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from trace_app.db.migrate import BackupError, DatabaseTooNewError
from trace_app.start_errors import StartError
from trace_app.storage.lock import DataDirInUseError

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
        self.log: Path = root / "log"  # what TRACE has written since its start
        self.port: Path = root / "port"  # where a running TRACE listens, if any
        self.images: Path = root / "images"  # the ones downloaded, a line each
        self.images.touch()
        self.new_files: Path = root / "new files"  # what a new image brings for the folder
        self.program("docker", self.docker_script())
        # Dialogs (macOS) take their answers from a file, one line each.
        self.program("osascript", f'head -n 1 "{self.answers}"; sed -i.old 1d "{self.answers}"')
        for name in ("xdg-mime", "register", "curl", "sleep"):
            self.program(name, "exit 0")

    def docker_script(self) -> str:
        return f"""echo "$@" >> "{self.docker}"
case "$1 $2" in
    "compose port") cat "{self.port}" 2>/dev/null ;;
    "compose logs") cat "{self.log}" 2>/dev/null ;;
    "compose config") sed -n 's/^ *image: //p' compose.yaml ;;
    "image inspect") grep -qx "$3" "{self.images}" ;;
    "pull "*) [ ! -e "{self.docker}.offline" ] && echo "$2" >> "{self.images}" ;;
    "create "*) echo container-1 ;;
    "cp "*) cp -R "{self.new_files}/." "$3" ;;
esac"""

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
        [script] = self.home.rglob("link.sh")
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
        "trace://update",
        "trace://update/last",
        "trace://update/KEY",  # not a release
        "trace://update/KEY/0.9.0",
        "trace://move",
        "trace://move/last",
        "trace://move/KEY",
        "trace://move/KEY/tmp",
        "file:///etc",
        "",
    ],
)
def test_any_other_link_opens_nothing(computer: Computer, tmp_path: Path, link: str) -> None:
    computer.run(LAUNCHER / "setup-link.sh", str(tmp_path / "data"))
    key = str(json.loads((tmp_path / "data" / "launcher.json").read_text())["key"])
    assert computer.open_link(link.replace("KEY", key)) is None


def copy_of_trace(folder: Path) -> Path:
    """A released TRACE: without the Dockerfile the project has."""
    project: Path = folder / "trace"
    shutil.copytree(LAUNCHER, project / "launcher")
    (project / "compose.yaml").write_text(compose("0.1.0"))
    return project


def compose(version: str) -> str:
    return f"services:\n  trace:\n    image: ghcr.io/mocatex/trace:{version}\n"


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
    assert env == f"TRACE_DATA_PATH='{data}'\n"
    assert (data / "launcher.json").exists()
    calls: str = computer.docker.read_text()
    assert "pull ghcr.io/mocatex/trace:0.1.0" in calls
    assert "compose up -d --no-build" in calls
    assert computer.opened.read_text() == "http://localhost:8723"

    assert start(computer, project, choice="/elsewhere").returncode == 0  # not asked again
    assert (project / ".env").read_text() == env


@pytest.mark.parametrize(
    ("error", "said", "stops", "looks"),
    [
        (DatabaseTooNewError("0099"), "a newer version of TRACE has used your exams", True, 1),
        (BackupError("disk full"), "couldn't make a copy of its database", True, 1),
        # A lock can be left over and ends by itself: TRACE gets the time for that.
        (DataDirInUseError("In use"), "another TRACE is using the same folder", False, 60),
    ],
)
def test_if_trace_cant_start_the_script_says_why(
    computer: Computer, tmp_path: Path, error: StartError, said: str, stops: bool, looks: int
) -> None:
    project: Path = copy_of_trace(tmp_path)
    asked: Path = tmp_path / "asked"
    computer.program("curl", f'echo >> "{asked}"; exit 1')
    computer.log.write_text(f"INFO: Waiting for application startup.\nERROR: {error.log_line}\n")
    done = start(computer, project)
    assert done.returncode != 0
    assert said in done.stderr
    assert "doesn't answer" not in done.stderr
    assert ("compose stop" in computer.docker.read_text()) == stops
    assert len(asked.read_text().splitlines()) == looks
    assert not computer.opened.exists()


def test_without_a_known_reason_the_script_points_to_the_log(
    computer: Computer, tmp_path: Path
) -> None:
    computer.program("curl", "exit 1")
    computer.log.write_text("Traceback ...\n")
    done = start(computer, copy_of_trace(tmp_path))
    assert done.returncode != 0
    assert "TRACE doesn't answer. Its log: docker compose logs" in done.stderr


@pytest.mark.parametrize("file", ["compose.yaml", "compose.dev.yaml", "release/compose.yaml"])
def test_docker_gives_trace_the_time_to_stop(file: str) -> None:
    """Without it, some Dockers kill TRACE after a second, and its lock stays behind."""
    assert "\n    stop_grace_period: 30s" in (LAUNCHER.parent / file).read_text()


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


def test_an_existing_data_folder_is_used_without_asking(computer: Computer, tmp_path: Path) -> None:
    project: Path = copy_of_trace(tmp_path)
    (computer.home / "TRACE-data").mkdir()
    assert start(computer, project, choice="/elsewhere").returncode == 0
    assert not (project / ".env").exists()  # so nothing may depend on what's in it


@pytest.mark.parametrize("file", ["compose.yaml", "release/compose.yaml"])
def test_real_exams_are_graded_by_claude_without_any_settings(file: str) -> None:
    compose_file: str = (LAUNCHER.parent / file).read_text()
    assert "TRACE_GRADER_BACKEND: ${TRACE_GRADER_BACKEND:-cli}" in compose_file


def test_a_synced_folder_is_refused(computer: Computer, tmp_path: Path) -> None:
    project: Path = copy_of_trace(tmp_path)
    done = start(computer, project, choice=str(tmp_path / "OneDrive" / "Schule"))
    assert "synced to the cloud" in done.stdout
    assert not (tmp_path / "OneDrive").exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="iCloud")
@pytest.mark.parametrize("synced", [True, False])
def test_documents_is_refused_if_icloud_syncs_it(
    computer: Computer, tmp_path: Path, synced: bool
) -> None:
    project: Path = copy_of_trace(tmp_path)
    exams: Path = computer.home / "Documents" / "exams"
    computer.answers.write_text(f"Choose another folder\n{exams}/\n")
    computer.program("defaults", f'[ "$3" = FXICloudDriveDocuments ] && echo {int(synced)}')
    done = computer.run(project / "launcher" / "start.sh")
    assert ("synced to the cloud" in done.stdout) is synced
    assert exams.exists() is not synced


def test_if_the_exams_arent_there_trace_asks_instead_of_starting_empty(
    computer: Computer, tmp_path: Path
) -> None:
    project: Path = copy_of_trace(tmp_path)
    env: Path = project / ".env"
    gone: Path = tmp_path / "exams"
    env.write_text(f"TRACE_DATA_PATH='{gone}'\n")

    def start_with(choice: Path) -> subprocess.CompletedProcess[str]:
        computer.answers.write_text(f"{choice}/\n")
        return computer.run(project / "launcher" / "start.sh", answers=f"{choice}\n")

    moved: Path = tmp_path / "moved"
    moved.mkdir()
    done = start_with(moved)  # no exams in it
    assert done.returncode == 1
    assert "your exams weren't found" in done.stderr
    assert not gone.exists()
    assert "compose up" not in computer.docker.read_text()

    (moved / "db.sqlite").touch()
    assert start_with(moved).returncode == 0
    assert env.read_text() == f"TRACE_DATA_PATH='{moved}'\n"


def test_in_the_project_folder_trace_is_built(computer: Computer, tmp_path: Path) -> None:
    project: Path = copy_of_trace(tmp_path)
    (project / "Dockerfile").touch()
    (project / ".env").write_text("TRACE_PORT=8005\n")
    assert start(computer, project).returncode == 0
    calls: str = computer.docker.read_text()
    assert "compose build" in calls
    assert "pull" not in calls
    assert computer.opened.read_text() == "http://localhost:8005"


# ---- Updates ----


@pytest.fixture
def installed(computer: Computer, tmp_path: Path) -> Path:
    """TRACE 0.1.0, started once; 0.2.0 has another start file and a changed one."""
    project: Path = copy_of_trace(tmp_path)
    assert start(computer, project).returncode == 0
    shutil.copytree(LAUNCHER, computer.new_files / "launcher")
    (computer.new_files / "launcher" / "new.sh").touch()
    # Replaced while it runs: must not matter.
    (computer.new_files / "launcher" / "update.sh").write_text("echo broken; exit 1\n" * 200)
    (computer.new_files / "compose.yaml").write_text(compose("0.2.0"))
    computer.docker.unlink()
    computer.opened.unlink()
    return project


def ask_for(computer: Computer, version: str) -> Path:
    """What TRACE does on "Update now"."""
    request: Path = computer.home / "TRACE-data" / "internal" / "wanted-version"
    request.parent.mkdir(exist_ok=True)
    request.write_text(f"{version}\n")
    return request


def test_an_update_replaces_the_files_and_starts_the_new_version(
    computer: Computer, installed: Path
) -> None:
    env: str = (installed / ".env").read_text()
    request: Path = ask_for(computer, "0.2.0")
    done = computer.run(installed / "launcher" / "update.sh")
    assert done.returncode == 0, done.stdout + done.stderr

    assert (installed / "compose.yaml").read_text() == compose("0.2.0")
    assert (installed / "launcher" / "new.sh").exists()
    assert (installed / ".env").read_text() == env
    assert not request.exists()
    assert not computer.opened.exists()  # TRACE's page is open already
    calls: list[str] = computer.docker.read_text().splitlines()
    pull: int = calls.index("pull ghcr.io/mocatex/trace:0.2.0")
    up: int = calls.index("compose up -d --no-build --timeout 30")
    assert pull < up < calls.index("image rm ghcr.io/mocatex/trace:0.1.0")


def test_after_an_update_that_changes_the_port_the_new_address_opens(
    computer: Computer, installed: Path
) -> None:
    ask_for(computer, "0.2.0")
    computer.port.write_text("127.0.0.1:8000\n")
    done = computer.run(installed / "launcher" / "update.sh")
    assert done.returncode == 0, done.stderr
    assert computer.opened.read_text() == "http://localhost:8723"


def test_a_failed_download_changes_nothing(computer: Computer, installed: Path) -> None:
    Path(f"{computer.docker}.offline").touch()
    request: Path = ask_for(computer, "0.2.0")
    done = computer.run(installed / "launcher" / "update.sh")
    assert done.returncode == 1
    assert "Nothing has changed" in done.stderr
    assert (installed / "compose.yaml").read_text() == compose("0.1.0")
    assert "compose up" not in computer.docker.read_text()
    assert request.exists()  # so it can be tried again


@pytest.mark.parametrize("version", ["latest", "0.2.0;ls", "../x", ""])
def test_only_a_version_number_is_downloaded(
    computer: Computer, installed: Path, version: str
) -> None:
    ask_for(computer, version)
    assert computer.run(installed / "launcher" / "update.sh").returncode == 1
    assert not computer.docker.exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="Linux opens one of many terminals")
def test_the_update_link_works_only_when_trace_asked_for_it(
    computer: Computer, installed: Path
) -> None:
    computer.program("open", f'echo "$3" > "{computer.opened}"')  # open -a Terminal <file>
    marker: Json = json.loads((computer.home / "TRACE-data" / "launcher.json").read_text())
    assert marker["can_update"] is True
    link: str = f"trace://update/{marker['key']}"
    assert computer.open_link(link) is None

    ask_for(computer, "0.2.0")
    command: str | None = computer.open_link(link)
    assert command is not None
    done = computer.run(Path(command.strip()))
    assert done.returncode == 0, done.stderr
    assert (installed / "compose.yaml").read_text() == compose("0.2.0")


# ---- Moving the data folder ----


def move(
    computer: Computer, project: Path, to: Path, *, sure: bool = True, delete: bool = False
) -> subprocess.CompletedProcess[str]:
    """Runs move.sh as if the teacher chose `to`, agreed, and deleted the old folder or not."""
    if sys.platform == "darwin":
        buttons: list[str] = ["Move" if sure else "Cancel", "Delete it" if delete else "Keep it"]
        computer.answers.write_text("\n".join([f"{to}/", *buttons]) + "\n")
    typed: list[str] = [str(to), "yes" if sure else "", "yes" if delete else ""]
    return computer.run(project / "launcher" / "move.sh", answers="\n".join(typed) + "\n")


@pytest.fixture
def exams(computer: Computer, installed: Path) -> Path:
    """The data folder of `installed`, with something in it."""
    data: Path = computer.home / "TRACE-data"
    (data / "db.sqlite").write_text("exams")
    (data / "scans" / "M319").mkdir(parents=True)
    (data / "scans" / "M319" / "Müller.pdf").write_text("scan")
    with (installed / ".env").open("a") as env:
        env.write("TRACE_LOG_LEVEL=DEBUG\n")
    return data


@pytest.mark.parametrize("delete", [True, False])
def test_the_data_folder_moves_with_everything_in_it(
    computer: Computer, installed: Path, exams: Path, tmp_path: Path, delete: bool
) -> None:
    new: Path = tmp_path / "It's my school"
    done = move(computer, installed, new, delete=delete)
    assert done.returncode == 0, done.stdout + done.stderr
    assert (new / "db.sqlite").read_text() == "exams"
    assert (new / "scans" / "M319" / "Müller.pdf").read_text() == "scan"
    assert json.loads((new / "launcher.json").read_text())["path"] == str(new.resolve())
    env: list[str] = (installed / ".env").read_text().splitlines()
    assert env == ["TRACE_LOG_LEVEL=DEBUG", f'TRACE_DATA_PATH="{new.resolve()}"']
    calls: list[str] = computer.docker.read_text().splitlines()
    assert calls.index("compose stop") < calls.index("compose up -d --no-build --timeout 30")
    assert exams.exists() is not delete


def test_a_folder_moved_by_hand_is_used_as_it_is(
    computer: Computer, installed: Path, exams: Path, tmp_path: Path
) -> None:
    new: Path = tmp_path / "moved"
    exams.rename(new)
    if sys.platform == "darwin":
        computer.answers.write_text(f"{new}/\nUse it\n")
    done = computer.run(installed / "launcher" / "move.sh", answers=f"{new}\nyes\n")
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"TRACE_DATA_PATH='{new.resolve()}'" in (installed / ".env").read_text()
    assert (new / "db.sqlite").read_text() == "exams"


@pytest.mark.parametrize("to", ["cancelled", "same", "inside", "cloud", "used"])
def test_a_move_that_cant_be_done_changes_nothing(
    computer: Computer, installed: Path, exams: Path, tmp_path: Path, to: str
) -> None:
    used: Path = tmp_path / "used"
    (used / "TRACE-data").mkdir(parents=True)
    (used / "TRACE-data" / "notes.txt").touch()
    chosen: dict[str, Path] = {
        "cancelled": tmp_path / "new",
        "same": exams,
        "inside": exams / "new",
        "cloud": tmp_path / "Dropbox" / "new",
        "used": used,
    }
    env: str = (installed / ".env").read_text()
    done = move(computer, installed, chosen[to], sure=to != "cancelled")
    assert done.returncode == 1
    assert "Nothing has changed" in done.stderr
    assert (installed / ".env").read_text() == env
    assert "compose stop" not in computer.docker.read_text()
    assert to == "same" or to == "used" or not chosen[to].exists()


def test_a_failed_copy_leaves_the_exams_where_they_were(
    computer: Computer, installed: Path, exams: Path, tmp_path: Path
) -> None:
    computer.program("diff", "exit 1")
    env: str = (installed / ".env").read_text()
    done = move(computer, installed, tmp_path / "new", delete=True)
    assert done.returncode == 1
    assert "stay where they were" in done.stderr
    assert (installed / ".env").read_text() == env
    assert (exams / "db.sqlite").exists()
    assert not (tmp_path / "new").exists()
    assert "compose start" in computer.docker.read_text()


def test_if_trace_cant_start_with_the_new_folder_it_uses_the_old_one(
    computer: Computer, installed: Path, exams: Path, tmp_path: Path
) -> None:
    failed: Path = tmp_path / "failed"  # the first start fails, e.g. a disk Docker can't see
    computer.program(
        "docker",
        f'[ "$2" = up ] && [ ! -e "{failed}" ] && touch "{failed}" && exit 1\n'
        + computer.docker_script(),
    )
    done = move(computer, installed, tmp_path / "new", delete=True)
    assert done.returncode == 1
    assert "uses the old one again" in done.stderr
    assert f"TRACE_DATA_PATH='{exams.resolve()}'" in (installed / ".env").read_text()
    assert (exams / "db.sqlite").exists()
    assert not (tmp_path / "new").exists()  # or it would be taken for the current data later


def test_hidden_files_in_the_new_folder_survive_a_failed_copy(
    computer: Computer, installed: Path, exams: Path, tmp_path: Path
) -> None:
    computer.program("diff", "exit 1")
    chosen: Path = tmp_path / "chosen"
    chosen.mkdir()
    (chosen / ".hidden").touch()
    assert move(computer, installed, chosen).returncode == 1
    assert (chosen / ".hidden").exists()
    assert not (chosen / "TRACE-data").exists()


@pytest.mark.skipif(sys.platform != "darwin", reason="Linux opens one of many terminals")
def test_the_move_link_opens_the_script_in_a_window(
    computer: Computer, installed: Path, exams: Path, tmp_path: Path
) -> None:
    computer.program("open", f'echo "$3" > "{computer.opened}"')
    key = str(json.loads((exams / "launcher.json").read_text())["key"])
    command: str | None = computer.open_link(f"trace://move/{key}")
    assert command is not None
    computer.answers.write_text(f"{tmp_path / 'new'}\nMove\nKeep it\n")
    assert computer.run(Path(command.strip())).returncode == 0
    assert (tmp_path / "new" / "db.sqlite").exists()
