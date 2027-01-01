"""Requests that only read never wait for a job that writes, and never keep one waiting."""

import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError
from starlette.types import Message, Receive, Scope, Send

from tests.helpers import create_class, create_course, create_exam, create_module
from trace_app.config import Settings
from trace_app.db.engine import create_db_engine
from trace_app.llm.fake import FakeProvider
from trace_app.llm.provider import Connection, ProviderSettings
from trace_app.storage.data_dir import DataDir
from trace_app.storage.lock import DataDirNotHeldError


@pytest.fixture
def writer(client: TestClient, settings: Settings) -> Iterator[sqlite3.Connection]:
    """Another connection, e.g. a job's, to begin a transaction with."""
    database: Path = DataDir(root=settings.data_dir).database
    with closing(
        sqlite3.connect(database, isolation_level=None, timeout=1, check_same_thread=False)
    ) as connection:
        yield connection


def test_pages_open_while_a_job_writes(client: TestClient, writer: sqlite3.Connection) -> None:
    class_id: int = create_class(client)
    module_id: int = create_module(client)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("UPDATE school_class SET name = 'not saved yet'")
    begin: float = time.monotonic()
    for path in (
        *("/api/health", "/api/classes", f"/api/classes/{class_id}", f"/api/modules/{module_id}"),
        *(
            "/api/courses",
            "/api/exams",
            "/api/jobs",
            "/api/trash",
            "/api/updates",
            "/api/settings/ai",
        ),
    ):
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        assert "not saved yet" not in response.text
    assert time.monotonic() - begin < 2  # it would be given up only after 30 seconds
    writer.execute("COMMIT")
    assert client.get("/api/classes").json()[0]["name"] == "not saved yet"


def test_a_reading_connection_cant_write_and_keeps_nobody_waiting(tmp_path: Path) -> None:
    writing: Engine = create_db_engine(tmp_path / "db.sqlite")
    with writing.begin() as connection:
        connection.execute(text("CREATE TABLE note (text TEXT)"))
    reading: Engine = create_db_engine(tmp_path / "db.sqlite", read_only=True)
    with reading.connect() as reader:
        assert reader.execute(text("SELECT count(*) FROM note")).scalar() == 0
        with writing.begin() as connection:
            connection.execute(text("INSERT INTO note VALUES ('new')"))
        # One request sees one state, whatever happens meanwhile.
        assert reader.execute(text("SELECT count(*) FROM note")).scalar() == 0
        with pytest.raises(OperationalError, match="readonly"):
            reader.execute(text("DELETE FROM note"))
    with reading.connect() as reader:
        assert reader.execute(text("SELECT count(*) FROM note")).scalar() == 1
    reading.dispose()
    writing.dispose()


def test_a_reading_connection_checks_the_lock_too(tmp_path: Path) -> None:
    def check() -> None:
        raise DataDirNotHeldError("lost")

    engine: Engine = create_db_engine(tmp_path / "db.sqlite", check=check, read_only=True)
    with pytest.raises(DataDirNotHeldError), engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    engine.dispose()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/health"),
        ("GET", "/api/settings/ai"),
        ("POST", "/api/settings/ai/check"),
        ("POST", "/api/settings/ai/fake/usage-limit"),
    ],
)
def test_no_transaction_is_open_while_the_ai_is_asked_for_its_state(
    client: TestClient,
    writer: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    path: str,
) -> None:
    """Claude Code can take seconds to answer."""
    asked: list[str] = []
    real = FakeProvider.connection

    def connection(self: FakeProvider, settings: ProviderSettings) -> Connection:
        writer.execute("BEGIN IMMEDIATE")  # fails after a second if one is open
        writer.execute("ROLLBACK")
        asked.append("yes")
        return real(self, settings)

    monkeypatch.setattr(FakeProvider, "connection", connection)
    client.request(method, path)
    assert asked


def test_the_database_is_free_while_an_answer_is_sent(
    client: TestClient, writer: sqlite3.Connection
) -> None:
    """A slow or stalled download keeps nobody waiting."""
    course_id: int = create_course(client, create_class(client), create_module(client), "HS26")
    exam_id: int = create_exam(client, course_id)
    sent: list[str] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        async def free_then_send(message: Message) -> None:
            writer.execute("BEGIN IMMEDIATE")  # fails after a second if it's locked
            writer.execute("ROLLBACK")
            sent.append(str(message["type"]))
            await send(message)

        await client.app(scope, receive, free_then_send)

    checking = TestClient(app)
    assert checking.get(f"/api/exams/{exam_id}/file").status_code == 200
    assert checking.get(f"/api/exams/{exam_id}").status_code == 200
    # Saves, then reads the new exam for its answer, which begins another transaction.
    create_exam(checking, course_id, title="Test 2")
    assert sent.count("http.response.start") == 3


def test_reading_goes_on_while_many_write(client: TestClient) -> None:
    """Requests side by side, as in the browser: none fails, and every change is kept."""
    failed: list[int] = []

    def write(number: int) -> None:
        for n in range(5):
            code: int = client.post(
                "/api/modules", json={"code": f"m{number}{n}", "name": "M"}
            ).status_code
            if code != 201:
                failed.append(code)

    def read() -> None:
        for _ in range(20):
            code: int = client.get("/api/modules").status_code
            if code != 200:
                failed.append(code)

    threads = [threading.Thread(target=write, args=(n,)) for n in range(4)]
    threads += [threading.Thread(target=read) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert failed == []
    assert len(client.get("/api/modules").json()) == 20
