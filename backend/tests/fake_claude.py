"""A stand-in for the Claude Code CLI in TRACE's image, answering as Claude Code 2.1.346 does
(recorded or tested 27.12.2026), for the tests of the AI provider's settings and routes."""

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from tests.helpers import write_lock_free
from trace_app.llm.claude_cli import TOKEN, ClaudeCli, OnLine, Ran
from trace_app.llm.claude_code_provider import ClaudeCodeProvider
from trace_app.llm.claude_code_self_test import Capture
from trace_app.llm.provider import LoginAttempt, LoginError
from trace_app.storage.data_dir import DataDir

FIXTURES: Path = Path(__file__).parent / "fixtures" / "claude_cli"
LOGIN_EXPIRES: datetime = datetime(2027, 1, 15, 3, 7, 8, 222000, tzinfo=UTC)
"""A stored login's expiry, as `claude auth status` and the recorded call report it."""


def lines(name: str) -> list[str]:
    return (FIXTURES / name).read_text(encoding="utf-8").splitlines(keepends=True)


def with_account(name: str, account: dict[str, object]) -> list[str]:
    """A recorded model list whose account part is replaced."""
    answer = json.loads(lines(name)[0])
    answer["response"]["response"]["account"] = account
    return [json.dumps(answer) + "\n"]


BUILT_IN: list[str] = with_account(
    "models_not_logged_in.jsonl",
    {"apiProvider": "firstParty", "tokenSource": "CLAUDE_CODE_OAUTH_TOKEN"},
)
"""What Claude Code lists with only the token: its built-in short names (Opus 5.5)."""


class FakeClaude:
    """Claude Code with a stored login and/or the token in its environment. Like the real one,
    the token wins unless TRACE hides it; it lists the account's models with the login, the
    built-in list with the token, and answers every other call with a recorded call."""

    def __init__(
        self,
        *,
        stored: bool = False,
        token: bool = False,
        version: str = "2.1.346",
        call: str = "grade_ok.jsonl",
        login_expires_at: datetime = LOGIN_EXPIRES,
        data_dir: DataDir | None = None,
        answers: dict[str, list[str]] | None = None,
    ) -> None:
        self.stored: bool = stored
        self.token: bool = token
        self.version: str = version
        self.call: list[str] = lines(call)
        self.login_expires_at: datetime = login_expires_at
        self.data_dir: DataDir | None = data_dir
        self.account_models: list[str] = lines("models.jsonl")
        self.answers: dict[str, list[str]] = answers or {}
        """Per model, its own answer instead of `call` (e.g. model_not_found)."""
        self.no_login_call: list[str] = lines("not_logged_in.jsonl")
        self.wrong_token_call: list[str] = lines("token_invalid.jsonl")
        """How a fresh install answers a call (`fresh`): without a login, with a wrong token."""
        self.calls: list[list[str]] = []
        """The model calls (not the status or the model list)."""
        self.lock_free: list[bool] = []
        """For every list and call: whether others could write to the database meanwhile."""

    def __call__(
        self,
        args: Sequence[str],
        stdin: str,
        _timeout: float,
        on_line: OnLine,
        hide: frozenset[str] = frozenset(),
    ) -> Ran:
        token: bool = self.token and TOKEN not in hide
        if list(args) == ["--version"]:
            return _ran([f"{self.version} (Claude Code)\n"])
        if list(args) == ["auth", "status", "--json"]:
            answer: dict[str, object] = {"loggedIn": False, "authMethod": "none"}
            if token:
                answer = {"loggedIn": True, "authMethod": "oauth_token", "loginExpiresAt": None}
            elif self.stored:
                answer = {
                    "loggedIn": True,
                    "authMethod": "claude.ai",
                    "loginExpiresAt": self.login_expires_at.isoformat(),
                }
            return _ran([json.dumps(answer) + "\n"])
        if list(args) == ["auth", "logout"]:
            self.stored = False
            return _ran(["Successfully logged out from your Anthropic account.\n"])
        if self.data_dir is not None:
            self.lock_free.append(write_lock_free(self.data_dir.database))
        if "control_request" in stdin:
            if token:
                return _ran(BUILT_IN)
            return _ran(self.account_models if self.stored else lines("models_not_logged_in.jsonl"))
        self.calls.append(list(args))
        return _printed(self.answers.get(_model(args), self.call), on_line)

    def add_model(self, model: str, label: str) -> None:
        """A newer model comes out for the account."""
        answer = json.loads(self.account_models[0])
        answer["response"]["response"]["models"].insert(
            1,
            {
                "value": model,
                "resolvedModel": model,
                "displayName": label,
                "supportedEffortLevels": ["low", "medium", "high", "xhigh", "max"],
            },
        )
        self.account_models = [json.dumps(answer) + "\n"]

    def cli(self) -> ClaudeCli:
        return ClaudeCli(
            expected_version="2.1.346",
            run=self,
            models_cache_seconds=0,
            environ={TOKEN: "made-up-token"} if self.token else {},
        )

    def provider(self) -> ClaudeCodeProvider:
        cli: ClaudeCli = self.cli()
        return ClaudeCodeProvider(cli, login=FakeLogin(self, cli), fresh=self.fresh)

    def fresh(self, token: str | None) -> tuple[ClaudeCli, Capture]:
        """Claude Code as on a fresh install (the self-test): not logged in, or with only this
        token, which it can't check by itself."""
        claude = FakeClaude(token=token is not None, version=self.version)
        claude.call = self.wrong_token_call if token is not None else self.no_login_call
        capture = Capture(claude)
        environ: dict[str, str] = {TOKEN: token} if token is not None else {}
        return ClaudeCli(expected_version="2.1.346", run=capture, environ=environ), capture


class FakeLogin:
    """The login from TRACE's web page, without a process: "good-code#state" logs in."""

    def __init__(self, claude: FakeClaude, cli: ClaudeCli) -> None:
        self.claude: FakeClaude = claude
        self.cli: ClaudeCli = cli
        self.running: LoginAttempt | None = None

    def start(self, now: datetime) -> LoginAttempt:
        self.running = LoginAttempt(
            url="https://claude.ai/oauth/authorize?made-up", started_at=now, expires_at=now
        )
        return self.running

    def attempt(self, now: datetime) -> LoginAttempt | None:
        return self.running

    def finish(self, code: str) -> None:
        if self.running is None:
            raise LoginError("This login attempt has ended: start again for a new link")
        self.running = None
        if code != "good-code#state":
            raise LoginError("Couldn't log in: That code wasn't accepted.")
        self.claude.stored = True
        self.cli.forget()

    def cancel(self) -> None:
        self.running = None

    def logout(self) -> None:
        self.cli.logout()


def _model(args: Sequence[str]) -> str:
    return args[list(args).index("--model") + 1] if "--model" in args else ""


def _printed(answer: list[str], on_line: OnLine) -> Ran:
    """Line by line, stopped where TRACE stops reading (e.g. at the usage limit)."""
    for index, line in enumerate(answer):
        if on_line(line):
            return _ran(answer[: index + 1])
    return _ran(answer)


def _ran(output: list[str]) -> Ran:
    return Ran(lines=output, stderr="", returncode=0)
