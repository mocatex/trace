"""Claude Code as TRACE's AI provider (spec §7.5): grading with the teacher's own Claude
subscription, through the CLI in TRACE's Docker container.

It's logged in either from TRACE's web page (stored in its config volume; the main path) or
with the token from .env (`claude setup-token`; the fallback). A stored login wins: the token
is then hidden from Claude Code (decided with the teacher, 27.12.2026).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Final

from trace_app.domain.json import JSONObject, JSONValue
from trace_app.llm.backend import GraderBackend, GraderUnavailableError, ModelOption
from trace_app.llm.claude_cli import EFFORTS, ClaudeCli, ClaudeCliStatus, model_kind, newest
from trace_app.llm.claude_code import (
    ClaudeCodeBackend,
    CliChoice,
    check_connection,
    version_problem,
)
from trace_app.llm.claude_code_self_test import Capture, ClaudeCodeSelfTest, FreshCli, fresh_cli
from trace_app.llm.claude_install import ClaudeInstall
from trace_app.llm.claude_login import ClaudeLogin
from trace_app.llm.provider import (
    Connection,
    ConnectionReport,
    LoginFlow,
    ModelChoice,
    ModelList,
    ProviderId,
    ProviderSettings,
    SelfTest,
    Task,
    Trouble,
)

FAMILIES: Final[dict[Task, str]] = {"grading": "opus", "preparing": "sonnet"}
"""On first use: the newest Opus grades, the newest Sonnet prepares exercises."""
TOKEN_LIFETIME: Final[timedelta] = timedelta(days=365)
"""A token from `claude setup-token` is valid for one year."""
TOKEN_WARNING: Final[timedelta] = timedelta(days=30)
"""Warn a month before the token runs out (decided with the teacher, 27.12.2026)."""
LOGIN_WARNING: Final[timedelta] = timedelta(days=7)
"""A stored login runs out sooner and is renewed from TRACE's web page in a minute."""
NOT_HERE: Final[str] = "Claude Code runs only in TRACE's Docker container"


@dataclass(frozen=True)
class ClaudeCodeOptions:
    allow_extra_usage: bool = False
    """Go on with paid extra usage once the subscription's usage window is full. Off: the run
    pauses until the window resets (decided with the teacher, 27.12.2026)."""
    token_created_on: date | None = None
    """When the teacher created the token in .env (entered once in Settings): Claude Code
    knows no expiry date for a token, so TRACE warns a month before its year is up."""

    @classmethod
    def of(cls, options: JSONObject) -> ClaudeCodeOptions:
        created: JSONValue = options.get("token_created_on")
        return cls(
            allow_extra_usage=options.get("allow_extra_usage") is True,
            token_created_on=_day(created),
        )

    def json(self) -> JSONObject:
        return {
            "allow_extra_usage": self.allow_extra_usage,
            "token_created_on": self.token_created_on.isoformat()
            if self.token_created_on is not None
            else None,
        }

    @property
    def token_expires_at(self) -> datetime | None:
        if self.token_created_on is None:
            return None
        return datetime.combine(self.token_created_on, time(), tzinfo=UTC) + TOKEN_LIFETIME


class ClaudeCodeProvider:
    id: ProviderId = "claude_code"

    def __init__(
        self,
        cli: ClaudeCli | None,
        login: LoginFlow | None = None,
        fresh: FreshCli | None = None,
        install: ClaudeInstall | None = None,
    ) -> None:
        """`cli` is None outside TRACE's container: TRACE never runs the laptop's own Claude
        Code. `fresh`: Claude Code as on a fresh install, for the self-test. `install`: its
        download, still running after TRACE's first start."""
        self.cli: ClaudeCli | None = cli
        self._install: ClaudeInstall | None = install
        self._fresh: FreshCli | None = (
            fresh if fresh is not None or cli is None else fresh_cli(cli.expected_version)
        )
        self.available: bool = cli is not None
        self.login: LoginFlow | None = (
            (login if login is not None else ClaudeLogin(cli)) if cli is not None else None
        )

    def connection(self, settings: ProviderSettings) -> Connection:
        if self.cli is None:
            return Connection(credentials="none", trouble="unavailable")
        status: ClaudeCliStatus = self.cli.status()
        trouble, detail = _trouble(status, self._install)
        if status.credentials == "login":
            expires_at: datetime | None = status.login_expires_at
            warn_before: timedelta = LOGIN_WARNING
        else:
            expires_at = (
                ClaudeCodeOptions.of(settings.options).token_expires_at
                if status.credentials == "token"
                else None
            )
            warn_before = TOKEN_WARNING
        return Connection(
            credentials=status.credentials,
            trouble=trouble,
            trouble_detail=detail,
            version=status.version,
            expected_version=status.expected_version,
            expires_at=expires_at,
            warn_before=warn_before,
            account_models=status.credentials == "login",
        )

    def models(self) -> ModelList:
        return self._cli().models()

    def default_choice(self, listing: ModelList, task: Task) -> ModelChoice:
        if listing.source == "none":
            raise GraderUnavailableError(
                "Claude Code isn't logged in, so it can't tell which models your account offers"
            )
        family: str = FAMILIES[task]
        option: ModelOption | None = newest(listing.models, family)
        if option is None:
            raise GraderUnavailableError(f"Claude Code offers no {family.title()} model")
        effort: str = EFFORTS[task]
        return ModelChoice(model=option.id, effort=effort if effort in option.efforts else None)

    def newer(self, listing: ModelList, choice: ModelChoice) -> ModelOption | None:
        chosen: tuple[str, tuple[int, int]] | None = model_kind(choice.model)
        if chosen is None:
            return None
        family, version = chosen
        candidate: ModelOption | None = newest(listing.models, family)
        if candidate is None:
            return None
        found: tuple[str, tuple[int, int]] | None = model_kind(candidate.id)
        return candidate if found is not None and found[1] > version else None

    def check(self, settings: ProviderSettings, now: datetime) -> ConnectionReport:
        if self.cli is None:
            return ConnectionReport(checked_at=now, problem=NOT_HERE)
        problem: str | None = version_problem(self.cli.status())  # needs no model yet
        if problem is not None:
            return ConnectionReport(checked_at=now, problem=problem)
        return check_connection(self.cli, _cli_choice(settings, "grading"), now)

    def grader(
        self,
        settings: Callable[[], ProviderSettings],
        report: Callable[[ConnectionReport], None],
        task: Task = "grading",
    ) -> GraderBackend:
        return ClaudeCodeBackend(
            self._cli(), choice=lambda: _cli_choice(settings(), task), report=report
        )

    def self_test(self, settings: ProviderSettings, with_grading: bool) -> SelfTest | None:
        """On a CLI of its own that keeps what each run printed (and caches nothing)."""
        if self.cli is None or self._fresh is None:
            return None
        capture = Capture(self.cli.runner)
        return ClaudeCodeSelfTest(
            cli=ClaudeCli(
                expected_version=self.cli.expected_version, run=capture, environ=self.cli.environ
            ),
            capture=capture,
            fresh=self._fresh,
            grading=settings.grading if with_grading else None,
            with_grading=with_grading,
            default_choice=self.default_choice,
        )

    def _cli(self) -> ClaudeCli:
        if self.cli is None:
            raise GraderUnavailableError(NOT_HERE)
        return self.cli


def _cli_choice(settings: ProviderSettings, task: Task) -> CliChoice:
    chosen: ModelChoice | None = settings.grading if task == "grading" else settings.preparing
    if chosen is None:
        raise GraderUnavailableError(f"No model is chosen for {task} yet")
    return CliChoice(
        model=chosen.model,
        effort=chosen.effort,
        allow_extra_usage=ClaudeCodeOptions.of(settings.options).allow_extra_usage,
    )


def _trouble(
    status: ClaudeCliStatus, install: ClaudeInstall | None
) -> tuple[Trouble | None, str | None]:
    """What's wrong with the program itself, and the details of its download."""
    if status.version is None:
        if install is None or install.state == "installed":
            return "missing", None
        if install.state == "downloading":
            return "downloading", f"{install.progress:.0%}".replace("%", " %")
        return "download_failed", install.problem
    if status.version != status.expected_version:
        return "wrong_version", None
    return None, None


def _day(value: JSONValue) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None
