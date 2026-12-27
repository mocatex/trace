"""/api/settings/claude-code and the sidebar's warning in /api/health (spec §7.5)."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from trace_app.llm.claude_cli import ClaudeCli, OnLine, Ran

FIXTURES: Path = Path(__file__).parents[1] / "fixtures" / "claude_cli"
URL: str = "/api/settings/claude-code"


class Claude:
    """Claude Code of TRACE's image, logged in with a login that expires in `days`."""

    def __init__(self, days: float) -> None:
        self.models: list[str] = (FIXTURES / "models.jsonl").read_text().splitlines(keepends=True)
        call: list[dict[str, object]] = [
            json.loads(line) for line in (FIXTURES / "grade_ok.jsonl").read_text().splitlines()
        ]
        expires: datetime = datetime.now(tz=UTC) + timedelta(days=days)
        for event in call:
            if event["type"] == "result":
                event["credential_expires_at"] = expires.isoformat()
        self.call: list[str] = [json.dumps(event) + "\n" for event in call]
        self.calls: int = 0

    def __call__(self, args: Sequence[str], stdin: str, _timeout: float, on: OnLine) -> Ran:
        if list(args) == ["--version"]:
            return Ran(lines=["2.1.346 (Claude Code)\n"], stderr="", returncode=0)
        if list(args[:2]) == ["auth", "status"]:
            return Ran(
                lines=['{"loggedIn": true, "authMethod": "oauth_token"}\n'], stderr="", returncode=0
            )
        if "control_request" in stdin:
            return Ran(lines=self.models, stderr="", returncode=0)
        self.calls += 1
        for line in self.call:
            on(line)
        return Ran(lines=self.call, stderr="", returncode=0)


def in_container(client: TestClient, claude: Claude) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    app.state.claude_cli = ClaudeCli(expected_version="2.1.346", run=claude)


def test_natively_there_is_no_claude_code(client: TestClient) -> None:
    found = client.get(url=URL).json()
    checked = client.post(url=f"{URL}/check")

    assert found["in_container"] is False
    assert found["issue"] is None
    assert (checked.status_code, checked.json()["code"]) == (409, "not_in_container")


def test_before_the_first_call_only_claude_codes_own_answers_are_known(
    client: TestClient,
) -> None:
    in_container(client, Claude(days=200))

    found = client.get(url=URL).json()

    assert found == {
        "in_container": True,
        "in_use": False,  # the tests' TRACE grades with the fake grader
        "version": "2.1.346",
        "expected_version": "2.1.346",
        "logged_in": True,
        "auth_method": "oauth_token",
        "grading": None,
        "preparing": None,
        "models_from": None,
        "report": None,
        "issue": None,
    }


def test_check_connection(client: TestClient) -> None:
    claude = Claude(days=200)
    in_container(client, claude)

    response = client.post(url=f"{URL}/check")

    assert response.status_code == 200
    found = response.json()
    assert found["grading"] == {"model": "claude-opus-5-6", "effort": "high"}
    assert found["models_from"] == "account"
    assert found["report"]["problem"] is None
    assert found["report"]["five_hour"]["used"] == 0.37
    assert found["issue"] is None
    assert claude.calls == 1
    assert client.get(url=URL).json()["report"] == found["report"]  # stored


def test_the_sidebar_warns_before_the_login_expires(client: TestClient) -> None:
    in_container(client, Claude(days=19))
    client.post(url=f"{URL}/check")

    issue = client.get(url="/api/health").json()["claude_issue"]

    assert (issue["kind"], issue["severity"]) == ("expires_soon", "warning")
    assert issue["expires_at"] is not None
