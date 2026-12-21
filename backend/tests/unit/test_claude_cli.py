import json

from trace_app.llm.claude_cli import ClaudeCli, ClaudeCliStatus


def fake_claude(version: str | None, auth: dict[str, object] | None) -> ClaudeCli:
    """A ClaudeCli whose `claude` answers with the given version and `auth status`."""

    def run(args: list[str]) -> str | None:
        if args == ["--version"]:
            return f"{version} (Claude Code)" if version is not None else None
        return json.dumps(obj=auth) if auth is not None else None

    return ClaudeCli(expected_version="2.1.346", run=run)


def test_logged_in() -> None:
    claude_cli: ClaudeCli = fake_claude(
        version="2.1.346",
        auth={
            "loggedIn": True,
            "authMethod": "claude.ai",
            "loginExpiresAt": "2027-01-15T03:07:09.041Z",
            "email": "teacher@example.com",
        },
    )

    status: ClaudeCliStatus = claude_cli.status()

    assert status.version == "2.1.346"
    assert status.logged_in
    assert status.auth_method == "claude.ai"
    assert status.login_expires_at is not None
    assert status.login_expires_at.year == 2027
    assert "teacher@example.com" not in status.model_dump_json()  # never passed on


def test_not_logged_in() -> None:
    status: ClaudeCliStatus = fake_claude(version="2.1.346", auth={"loggedIn": False}).status()

    assert not status.logged_in
    assert status.auth_method is None
    assert status.login_expires_at is None


def test_cli_missing() -> None:
    status: ClaudeCliStatus = fake_claude(version=None, auth=None).status()

    assert status.version is None
    assert not status.logged_in


def test_unreadable_auth_output_counts_as_not_logged_in() -> None:
    def run(args: list[str]) -> str | None:
        return "2.1.346 (Claude Code)" if args == ["--version"] else "Error: something"

    status: ClaudeCliStatus = ClaudeCli(expected_version="2.1.346", run=run).status()

    assert status.version == "2.1.346"
    assert not status.logged_in


def test_status_is_cached() -> None:
    calls: list[list[str]] = []

    def run(args: list[str]) -> str | None:
        calls.append(args)
        return "2.1.346 (Claude Code)" if args == ["--version"] else '{"loggedIn": true}'

    claude_cli = ClaudeCli(expected_version="2.1.346", run=run)
    claude_cli.status()
    claude_cli.status()

    assert len(calls) == 2  # --version and auth status, once each
