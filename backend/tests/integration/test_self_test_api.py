"""/api/settings/ai/self-test (M8 step 4b): the checks run one after another in the background;
Settings follows them, and a failed test comes with a report for GitHub."""

import threading
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.fake_claude import FakeClaude, lines
from trace_app.llm.claude_code_self_test import FREE, PAID, UNKNOWN_MODEL
from trace_app.llm.provider import CheckResult, Connection, ProviderSettings, SelfTest
from trace_app.services.self_test import SelfTests

URL: str = "/api/settings/ai"


def app_of(client: TestClient) -> FastAPI:
    app = client.app
    assert isinstance(app, FastAPI)
    return app


def with_claude(client: TestClient, claude: FakeClaude) -> None:
    app_of(client).state.ai_provider = claude.provider()


def finished(client: TestClient) -> Any:  # noqa: ANN401 -- JSON
    self_tests = app_of(client).state.self_tests
    assert isinstance(self_tests, SelfTests)
    self_tests.join(timeout=30)
    return client.get(url=f"{URL}/self-test").json()


def logged_in() -> FakeClaude:
    return FakeClaude(stored=True, answers={UNKNOWN_MODEL: lines("model_not_found.jsonl")})


def test_the_fake_grader_has_none(client: TestClient) -> None:
    started = client.post(url=f"{URL}/self-test", json={"with_grading": False})

    assert client.get(url=URL).json()["can_self_test"] is False
    assert (started.status_code, started.json()["code"]) == (409, "no_self_test")
    assert client.get(url=f"{URL}/self-test").json() is None


def test_the_free_checks_pass(client: TestClient) -> None:
    with_claude(client, logged_in())

    started: Any = client.post(url=f"{URL}/self-test", json={"with_grading": False}).json()
    found: Any = finished(client)

    assert [check["id"] for check in started["checks"]] == list(FREE)
    assert started["passed"] is None
    assert (found["passed"], found["needs_update"], found["report"]) == (True, False, None)
    assert {check["state"] for check in found["checks"]} == {"passed"}
    assert found["checks"][0]["values"] == {"version": "2.1.346"}
    last: Any = client.get(url=URL).json()["last_self_test"]
    assert (last["passed"], last["with_grading"], last["version"]) == (True, False, "2.1.346")
    assert client.get(url=URL).json()["report"] is None  # no paid call, nothing reported


def test_with_grading_the_connection_is_reported_too(client: TestClient) -> None:
    with_claude(client, logged_in())

    client.post(url=f"{URL}/self-test", json={"with_grading": True})
    found: Any = finished(client)

    assert [check["id"] for check in found["checks"]] == list(FREE + PAID)
    assert found["passed"] is True
    assert client.get(url=URL).json()["report"]["problem"] is None
    assert client.get(url=URL).json()["grading"]["model"] == "claude-opus-5-6"  # picked first


def test_a_failed_test_comes_with_a_report(client: TestClient) -> None:
    claude: FakeClaude = logged_in()
    claude.version = "2.1.999"
    with_claude(client, claude)

    client.post(url=f"{URL}/self-test", json={"with_grading": False})
    found: Any = finished(client)

    assert (found["passed"], found["needs_update"]) == (False, True)
    version: Any = found["checks"][0]
    assert (version["state"], version["remedy"]) == ("failed", "update")
    report: Any = found["report"]
    assert isinstance(report, str)
    assert report.startswith("**Self-test failed**")
    assert "claude_code 2.1.999 (TRACE expects 2.1.346)" in report
    assert "| version | failed (update): " in report
    assert "| login | passed |" in report
    assert "@" not in report  # no account
    assert client.get(url=URL).json()["last_self_test"]["passed"] is False


def test_one_at_a_time(client: TestClient) -> None:
    gate = threading.Event()
    app_of(client).state.ai_provider = Gated(gate)

    first = client.post(url=f"{URL}/self-test", json={"with_grading": False})
    assert GatedTest.entered.wait(timeout=30)
    second = client.post(url=f"{URL}/self-test", json={"with_grading": False})
    running: Any = client.get(url=f"{URL}/self-test").json()
    gate.set()
    found: Any = finished(client)

    assert first.status_code == 200
    assert (second.status_code, second.json()["code"]) == (409, "self_test_running")
    assert [check["state"] for check in running["checks"]] == ["running", "waiting"]
    assert [check["state"] for check in found["checks"]] == ["passed", "failed"]
    assert found["checks"][1]["remedy"] == "wait"
    assert "| second | failed (wait): The usage window is full |" in found["report"]


class Gated:
    """A provider whose first check waits until the test lets it go."""

    id = "claude_code"
    available = True
    login = None

    def __init__(self, gate: threading.Event) -> None:
        self.gate: threading.Event = gate

    def connection(self, settings: ProviderSettings) -> Connection:
        return Connection(credentials="login", version="2.1.346", expected_version="2.1.346")

    def self_test(self, settings: ProviderSettings, with_grading: bool) -> SelfTest:
        return GatedTest(self.gate)


class GatedTest:
    checks: tuple[str, ...] = ("first", "second")
    entered = threading.Event()
    """Set once the first check runs."""

    def __init__(self, gate: threading.Event) -> None:
        self.gate: threading.Event = gate

    def run(self, check: str) -> CheckResult:
        if check == "first":
            GatedTest.entered.set()
            assert self.gate.wait(timeout=30)
            return CheckResult(id=check, passed=True)
        return CheckResult(
            id=check, passed=False, problem="The usage window is full", remedy="wait"
        )
