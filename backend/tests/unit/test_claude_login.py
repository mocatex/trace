"""The login from TRACE's web page, with a stand-in for `claude auth login` that answers as
Claude Code 2.1.346 does (tested 27.12.2026): a link, then "Paste code here if prompted > "."""

import sys
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from trace_app.llm.claude_cli import TOKEN, ClaudeCli, OnLine, Ran
from trace_app.llm.claude_login import LIFETIME, ClaudeLogin, pasted_code
from trace_app.llm.provider import LoginAttempt, LoginError

NOW: datetime = datetime(2026, 12, 27, 15, 0, tzinfo=UTC)
LINK: str = "https://claude.ai/oauth/authorize?made-up-link"

STAND_IN: str = r"""
import os, sys
if os.environ.get("CLAUDE_CODE_OAUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY"):
    print("a token was passed on"); sys.exit(3)
mode = sys.argv[1]
if mode == "no-link":
    print("Error: no browser and no way to log in"); sys.exit(1)
if mode == "silent":
    sys.stdin.readline(); sys.exit(0)
print("Opening browser to sign in...")
print("If the browser didn't open, visit:")
print("https://claude.ai/oauth/authorize?made-up-link")
sys.stdout.write("Paste code here if prompted > "); sys.stdout.flush()
code = sys.stdin.readline().strip()
if code == "good-code#state":
    print("Login successful."); sys.exit(0)
print("Couldn't log in: That code wasn't accepted. Sign in again to get a new code.")
sys.exit(1)
"""


class Status:
    """Counts how often TRACE asks Claude Code's status."""

    def __init__(self) -> None:
        self.asked: int = 0

    def __call__(
        self,
        args: Sequence[str],
        _stdin: str,
        _timeout: float,
        _on_line: OnLine,
        _hide: frozenset[str] = frozenset(),
    ) -> Ran:
        if list(args) == ["--version"]:
            self.asked += 1
        return Ran(lines=[], stderr="", returncode=1)


def login(mode: str = "normal", cli: ClaudeCli | None = None, **timeouts: float) -> ClaudeLogin:
    return ClaudeLogin(
        cli or ClaudeCli(expected_version="2.1.346", run=Status(), environ={}),
        command=[sys.executable, "-u", "-c", STAND_IN, mode],
        **timeouts,
    )


@pytest.fixture(autouse=True)
def with_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    """As in TRACE's container with a token in .env: the login must not see it."""
    monkeypatch.setenv(TOKEN, "made-up-token")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up-key")


def test_the_link_then_the_code() -> None:
    flow: ClaudeLogin = login()

    attempt: LoginAttempt = flow.start(NOW)

    assert attempt == LoginAttempt(url=LINK, started_at=NOW, expires_at=NOW + LIFETIME)
    assert flow.attempt(NOW + timedelta(minutes=5)) == attempt
    flow.finish("  good-code#state\n")
    assert flow.attempt(NOW) is None  # done


def test_a_code_that_isnt_accepted_ends_the_attempt() -> None:
    flow: ClaudeLogin = login()
    flow.start(NOW)

    with pytest.raises(LoginError, match=r"^Couldn't log in: That code wasn't accepted\."):
        flow.finish("wrong#code")

    assert flow.attempt(NOW) is None
    with pytest.raises(LoginError, match="has ended: start again"):
        flow.finish("good-code#state")


def test_without_a_link_claude_codes_words_are_passed_on() -> None:
    with pytest.raises(LoginError, match="no browser and no way to log in"):
        login("no-link").start(NOW)


def test_no_link_in_time() -> None:
    with pytest.raises(LoginError, match="gave no link"):
        login("silent", link_timeout=0.5).start(NOW)


def test_an_attempt_runs_out() -> None:
    flow: ClaudeLogin = login()
    flow.start(NOW)

    assert flow.attempt(NOW + LIFETIME) is None
    with pytest.raises(LoginError, match="has ended"):
        flow.finish("good-code#state")


def test_starting_again_ends_the_attempt_before() -> None:
    flow: ClaudeLogin = login()
    first: LoginAttempt = flow.start(NOW)
    later: datetime = NOW + timedelta(minutes=1)

    second: LoginAttempt = flow.start(later)

    assert second.started_at == later != first.started_at
    flow.finish("good-code#state")  # the second one takes the code


def test_cancel() -> None:
    flow: ClaudeLogin = login()
    flow.start(NOW)

    flow.cancel()

    assert flow.attempt(NOW) is None


def test_an_empty_code_keeps_the_attempt() -> None:
    flow: ClaudeLogin = login()
    attempt: LoginAttempt = flow.start(NOW)

    with pytest.raises(LoginError, match="Paste the code"):
        flow.finish("   ")

    assert flow.attempt(NOW) == attempt
    flow.cancel()


def test_finishing_asks_claude_codes_status_again() -> None:
    status = Status()
    cli = ClaudeCli(expected_version="2.1.346", run=status, environ={})
    flow: ClaudeLogin = login(cli=cli)
    cli.status()  # remembered for a minute
    flow.start(NOW)

    flow.finish("good-code#state")
    cli.status()

    assert status.asked == 2


@pytest.mark.parametrize(
    ("pasted", "handed_on"),
    [
        ("  abc#def \n", "abc#def"),
        ("http://localhost:54545/callback?code=abc&state=def", "abc#def"),
        ("https://platform.claude.com/oauth/code/callback?code=abc&state=def", "abc#def"),
        ("https://example.com/no-code-here", "https://example.com/no-code-here"),
    ],
)
def test_the_pasted_code(pasted: str, handed_on: str) -> None:
    assert pasted_code(pasted) == handed_on
