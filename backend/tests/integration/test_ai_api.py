"""/api/settings/ai and the AI provider's part of /api/health (spec §7.5, build plan M8 step 2b)."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.fake_claude import FakeClaude
from trace_app.llm.claude_code_provider import ClaudeCodeProvider
from trace_app.llm.provider import Provider

URL: str = "/api/settings/ai"


def with_provider(client: TestClient, provider: Provider) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    app.state.ai_provider = provider


def test_the_fake_grader(client: TestClient) -> None:
    found: Any = client.get(url=URL).json()
    checked: Any = client.post(url=f"{URL}/check").json()
    login = client.post(url=f"{URL}/login")

    assert (found["provider"], found["credentials"], found["can_log_in"]) == (
        "fake",
        "not_needed",
        False,
    )
    assert (found["grading"], found["claude_code"]) == (None, None)
    assert found["fake"]["delay_seconds"] == 1.0
    assert checked["grading"] == {"model": "fake", "effort": None, "by_teacher": False}
    assert checked["report"]["problem"] is None
    assert (login.status_code, login.json()["code"]) == (409, "no_login")


def test_claude_code_outside_traces_container(client: TestClient) -> None:
    with_provider(client, ClaudeCodeProvider(None))

    found: Any = client.get(url=URL).json()
    checked: Any = client.post(url=f"{URL}/check").json()

    assert (found["available"], found["can_log_in"]) == (False, False)
    assert found["issue"] == {
        "kind": "unavailable",
        "severity": "error",
        "message": None,
        "expires_at": None,
    }
    assert checked["report"]["problem"] == "Claude Code runs only in TRACE's Docker container"


def test_claude_code_with_the_token_before_its_first_call(client: TestClient) -> None:
    with_provider(client, FakeClaude(token=True).provider())

    found: Any = client.get(url=URL).json()

    assert found == {
        "provider": "claude_code",
        "available": True,
        "version": "2.1.346",
        "expected_version": "2.1.346",
        "credentials": "token",
        "expires_at": None,  # unknown until the teacher enters the token's date
        "can_log_in": True,
        "login": None,
        "grading": None,
        "preparing": None,
        "models_from": None,
        "report": None,
        "issue": None,
        "claude_code": {
            "allow_extra_usage": False,
            "token_created_on": None,
            "token_expires_at": None,
        },
        "fake": None,
        "can_self_test": True,
        "last_self_test": None,
    }


def test_the_tokens_date(client: TestClient) -> None:
    with_provider(client, FakeClaude(token=True).provider())
    created: date = datetime.now(tz=UTC).date() - timedelta(days=350)

    found: Any = client.put(
        url=f"{URL}/claude-code",
        json={"token_created_on": created.isoformat(), "allow_extra_usage": False},
    ).json()

    assert found["claude_code"]["token_created_on"] == created.isoformat()
    assert found["expires_at"] == found["claude_code"]["token_expires_at"] is not None
    assert (found["issue"]["kind"], found["issue"]["severity"]) == ("expires_soon", "warning")
    tomorrow: date = datetime.now(tz=UTC).date() + timedelta(days=1)
    assert (
        client.put(
            url=f"{URL}/claude-code",
            json={"token_created_on": tomorrow.isoformat(), "allow_extra_usage": False},
        ).status_code
        == 422
    )


def test_logging_in_from_the_web_page(client: TestClient) -> None:
    claude = FakeClaude(token=True)
    with_provider(client, claude.provider())
    client.post(url=f"{URL}/check")  # picks from the built-in list

    started: Any = client.post(url=f"{URL}/login").json()
    refused = client.post(url=f"{URL}/login/code", json={"code": "wrong#code"})
    client.post(url=f"{URL}/login")
    logged_in: Any = client.post(url=f"{URL}/login/code", json={"code": "good-code#state"}).json()

    assert started["login"]["url"] == "https://claude.ai/oauth/authorize?made-up"
    assert (refused.status_code, refused.json()["code"]) == (409, "login_failed")
    assert "wasn't accepted" in refused.json()["detail"]
    assert logged_in["credentials"] == "login"
    assert logged_in["login"] is None
    assert logged_in["grading"] == {
        "model": "claude-opus-5-6",
        "effort": "medium",
        "by_teacher": False,
    }
    assert logged_in["models_from"] == "account"
    assert logged_in["expires_at"] is not None  # a stored login says when it ends


def test_cancelling_and_logging_out(client: TestClient) -> None:
    with_provider(client, FakeClaude(stored=True, token=True).provider())
    client.post(url=f"{URL}/login")

    cancelled: Any = client.delete(url=f"{URL}/login").json()
    logged_out: Any = client.post(url=f"{URL}/logout").json()

    assert cancelled["login"] is None
    assert (cancelled["credentials"], logged_out["credentials"]) == ("login", "token")


def test_claude_codes_options_only_with_claude_code(client: TestClient) -> None:
    response = client.put(
        url=f"{URL}/claude-code", json={"token_created_on": None, "allow_extra_usage": False}
    )

    assert (response.status_code, response.json()["code"]) == (409, "not_claude_code")


def test_the_sidebar_warns_a_week_before_a_stored_login_ends(client: TestClient) -> None:
    ends: datetime = datetime.now(tz=UTC) + timedelta(days=5)
    with_provider(client, FakeClaude(stored=True, login_expires_at=ends).provider())

    found: Any = client.get(url="/api/health").json()["ai"]

    assert (found["provider"], found["version"], found["credentials"]) == (
        "claude_code",
        "2.1.346",
        "login",
    )
    assert (found["issue"]["kind"], found["issue"]["severity"]) == ("expires_soon", "warning")


def test_the_models_and_the_teachers_choice(client: TestClient) -> None:
    claude = FakeClaude(stored=True)
    with_provider(client, claude.provider())
    client.post(url=f"{URL}/check")  # first use picks Opus 5.6 and Sonnet 5.6
    claude.add_model("claude-opus-5-7", "Opus 5.7")

    listed: Any = client.get(url=f"{URL}/models").json()
    chosen: Any = client.put(
        url=f"{URL}/models/grading", json={"model": "claude-opus-5-7", "effort": "max"}
    ).json()
    refused = client.put(url=f"{URL}/models/preparing", json={"model": "gpt-9", "effort": None})
    wrong_task = client.put(url=f"{URL}/models/marking", json={"model": "x", "effort": None})

    ids: list[str] = [model["id"] for model in listed["models"]]
    assert {"claude-opus-5-7", "claude-opus-5-6", "claude-sonnet-5-6"} <= set(ids)
    assert [model["older"] for model in listed["models"]] == sorted(
        model["older"] for model in listed["models"]
    )  # current models first, the older ones after them
    assert listed["source"] == "account"
    assert listed["newer"] == {
        "grading": {
            "id": "claude-opus-5-7",
            "label": "Opus 5.7",
            "description": "",
            "efforts": ["low", "medium", "high", "xhigh", "max"],
            "older": False,
        }
    }
    assert chosen["grading"] == {"model": "claude-opus-5-7", "effort": "max", "by_teacher": True}
    assert chosen["preparing"] == {
        "model": "claude-sonnet-5-6",
        "effort": "xhigh",
        "by_teacher": False,
    }
    assert (refused.status_code, refused.json()["code"]) == (409, "model_not_offered")
    assert wrong_task.status_code == 422


def test_the_models_when_claude_code_cant_list_them(client: TestClient) -> None:
    with_provider(client, ClaudeCodeProvider(None))

    listed = client.get(url=f"{URL}/models")

    assert (listed.status_code, listed.json()["code"]) == (409, "models_unavailable")
    assert listed.json()["detail"] == "Claude Code runs only in TRACE's Docker container"
