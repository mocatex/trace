"""Starting and stopping TRACE as a program of its own, as Docker does it."""

import os
import signal
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path

import pytest

from trace_app.storage.data_dir import DataDir

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="signals")

type Start = Callable[..., subprocess.Popen[str]]


@pytest.fixture
def port() -> int:
    with closing(socket.socket()) as free:
        free.bind(("127.0.0.1", 0))
        return int(free.getsockname()[1])


@pytest.fixture
def data_dir(tmp_path: Path, empty_database: Path) -> DataDir:
    data_dir = DataDir(root=tmp_path / "data")
    data_dir.root.mkdir()
    data_dir.database.write_bytes(empty_database.read_bytes())
    return data_dir


@pytest.fixture
def start(data_dir: DataDir, port: int) -> Iterator[Start]:
    """uvicorn with the same time limit for open requests as in the Dockerfile, but shorter."""
    started: list[subprocess.Popen[str]] = []

    def run() -> subprocess.Popen[str]:
        process: subprocess.Popen[str] = subprocess.Popen(
            [
                *(sys.executable, "-m", "uvicorn", "trace_app.main:create_app", "--factory"),
                *("--port", str(port), "--timeout-graceful-shutdown", "1"),
            ],
            env=os.environ
            | {
                "TRACE_DATA_DIR": str(data_dir.root),
                "TRACE_GRADER_BACKEND": "fake",
                "TRACE_NAME_READER": "false",
                "TRACE_DEV_TOOLS": "true",
            },
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        started.append(process)
        return process

    yield run
    for process in started:
        process.kill()
        process.communicate()


def wait_for_start(port: int) -> None:
    end: float = time.monotonic() + 30
    while True:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5):
                return
        except urllib.error.URLError, ConnectionError:
            assert time.monotonic() < end, "TRACE didn't start"
            time.sleep(0.05)


def post(port: int, path: str, body: str) -> None:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=body.encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=10):
        pass


def test_a_hanging_request_doesnt_keep_trace_from_stopping(
    start: Start, port: int, data_dir: DataDir
) -> None:
    """Otherwise Docker kills it, and the lock left behind keeps the next one from starting."""
    process = start()
    wait_for_start(port)
    with closing(socket.create_connection(("127.0.0.1", port))) as hanging:
        hanging.sendall(
            b"POST /api/modules HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\n"
            b"Content-Length: 5000\r\n\r\n{"  # the rest never comes
        )
        time.sleep(0.3)
        process.send_signal(signal.SIGTERM)
        output, _ = process.communicate(timeout=15)
    assert "Application shutdown complete" in output
    assert not data_dir.lock_file.exists()


def test_a_job_item_that_takes_too_long_stores_nothing_after_the_stop(
    start: Start, port: int, data_dir: DataDir
) -> None:
    process = start()
    wait_for_start(port)
    post(port, "/api/dev/demo-job", '{"count": 2, "seconds": 9}')

    def payload() -> str:
        with closing(sqlite3.connect(data_dir.database)) as connection:
            [(status, payload)] = connection.execute("SELECT status, payload FROM job").fetchall()
            return f"{status} {payload}"

    end: float = time.monotonic() + 5
    while not payload().startswith("running"):
        assert time.monotonic() < end, "the job didn't start"
        time.sleep(0.05)
    process.send_signal(signal.SIGTERM)
    output, _ = process.communicate(timeout=25)
    assert "Application shutdown complete" in output
    assert "Traceback" not in output
    assert not data_dir.lock_file.exists()
    assert payload().startswith("running")  # queued again at the next start
    assert '"finished": []' in payload()


def test_a_database_that_is_too_new_gives_one_line_in_the_log(
    start: Start, data_dir: DataDir
) -> None:
    with closing(sqlite3.connect(data_dir.database)) as connection:
        connection.execute("UPDATE alembic_version SET version_num = '9999'")
        connection.commit()
    process = start()
    output, _ = process.communicate(timeout=30)
    assert process.returncode != 0
    assert "TRACE can't start (database_too_new): The database is at revision 9999" in output
    assert "Traceback" not in output
    assert not data_dir.lock_file.exists()


def test_an_unknown_error_at_the_start_keeps_its_traceback(start: Start, data_dir: DataDir) -> None:
    data_dir.database.write_text("not a database" * 100)
    output, _ = start().communicate(timeout=30)
    assert "Traceback" in output
    assert "file is not a database" in output
