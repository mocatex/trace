"""AI providers (spec §7.5, build plan M8 step 2b): what TRACE needs from whichever service
grades the answers and prepares exercises.

Claude Code is the first real provider and the fake grader is one too; the Anthropic API (M16)
or OpenAI would each be one more class with the same parts. A provider lists its models,
picks the defaults, reports its connection, checks it with a tiny call, makes the grader, and
may offer a login from TRACE's web page. Its settings are stored per provider
(`services.ai`); only its own part of the Settings page knows anything provider-specific.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal, Protocol

from trace_app.domain.json import JSONObject
from trace_app.llm.backend import GraderBackend, ModelOption

ProviderId = Literal["claude_code", "fake"]
"""One per provider: the key of its stored settings and of its part of the Settings page."""

Task = Literal["grading", "preparing"]
"""What a model is chosen for: grading the answers, or preparing exercises (M8 step 5)."""

ListedFrom = Literal["account", "built_in", "none"]


@dataclass(frozen=True)
class ModelList:
    models: list[ModelOption]
    source: ListedFrom
    """"account": every model the provider offers this account. "built_in": only a list the
    provider ships with (Claude Code with a token can't see the account; newer models work all
    the same). "none": not logged in, so nothing can be chosen."""

    @property
    def signed_in(self) -> bool:
        return self.source != "none"


@dataclass(frozen=True)
class ModelChoice:
    model: str
    """The exact model, e.g. "claude-opus-5-6"."""
    effort: str | None = None
    """None for a model without effort levels."""
    by_teacher: bool = False
    """Chosen by the teacher in Settings, not picked by TRACE: picking again (after logging in,
    when the account's own list becomes readable) never replaces it."""


@dataclass(frozen=True)
class ProviderSettings:
    """What the teacher chose for one provider: a model and effort per task, the list they were
    picked from, and the provider's own options. On first use the provider picks the defaults
    and they stay until the teacher changes them: a newer model never takes over by itself, so
    the grades of one term aren't made by different models unnoticed (decided with the
    teacher, 27.12.2026)."""

    grading: ModelChoice | None = None
    preparing: ModelChoice | None = None
    listed_from: Literal["account", "built_in"] | None = None
    """Where the choices were picked from. "built_in": picked again from the account's own list
    as soon as the provider can read it (Claude Code after the web login)."""
    options: JSONObject = field(default_factory=dict)
    """The provider's own, in its own shape (e.g. `ClaudeCodeOptions`)."""

    def choice(self, task: Task) -> ModelChoice | None:
        return self.grading if task == "grading" else self.preparing


@dataclass(frozen=True)
class UsageWindow:
    """One of a subscription's usage windows, as a call reported it."""

    used: float
    """The share used: 0.37 is 37 %; above 1 when usage legitimately ran past it."""
    resets_at: datetime | None = None


@dataclass(frozen=True)
class ConnectionReport:
    """What the last call told about the connection: stored after every grading call and every
    check, shown in Settings (spec §7.5)."""

    checked_at: datetime
    problem: str | None = None
    """Why no answer could be graded (not logged in, an invalid token, a model the account
    can't use, the wrong version); None if the provider answered."""
    credential_expires_at: datetime | None = None
    five_hour: UsageWindow | None = None
    seven_day: UsageWindow | None = None
    using_extra_usage: bool = False
    """That call was billed as paid extra usage (a subscription's window was full)."""


Credentials = Literal["login", "token", "none", "not_needed"]
"""How the provider is connected: a login from TRACE's web page, a token from .env, nothing
yet, or nothing needed (the fake grader)."""

Trouble = Literal["unavailable", "missing", "downloading", "download_failed", "wrong_version"]


@dataclass(frozen=True)
class Connection:
    """What the provider knows about itself without calling a model (quick: it may ask its own
    software, which it remembers for a minute)."""

    credentials: Credentials
    trouble: Trouble | None = None
    """It can't work at all: not here ("unavailable", e.g. Claude Code outside TRACE's
    container), not installed (yet), or the wrong version."""
    trouble_detail: str | None = None
    """How far the download is ("45 %"), or why it failed."""
    version: str | None = None
    """Its software's version, where it has one (Claude Code's CLI)."""
    expected_version: str | None = None
    expires_at: datetime | None = None
    """When the credentials run out, as far as known without a call."""
    warn_before: timedelta = timedelta(days=30)
    """How long before `expires_at` Settings and the sidebar warn."""
    account_models: bool = False
    """It can list every model the account offers: choices picked from a built-in list are
    picked again."""


IssueKind = Literal[
    "unavailable",
    "missing",
    "downloading",
    "download_failed",
    "wrong_version",
    "not_logged_in",
    "failed",
    "expired",
    "expires_soon",
]


@dataclass(frozen=True)
class ProviderIssue:
    """The most important thing to fix about the provider, for the sidebar and Settings."""

    kind: IssueKind
    severity: Literal["error", "warning"]
    message: str | None = None
    """For "failed": what the last call reported; for a download, `trouble_detail`."""
    expires_at: datetime | None = None
    """For "expired" and "expires_soon"."""


@dataclass(frozen=True)
class LoginAttempt:
    """A login from TRACE's web page in progress: the teacher opens `url`, logs in there and
    pastes the code shown back into TRACE."""

    url: str
    started_at: datetime
    expires_at: datetime
    """After this the attempt is ended; a new one starts with a new link."""


class LoginError(Exception):
    """The login didn't work, e.g. a code that wasn't accepted; the message says why, in the
    provider's words."""


class LoginFlow(Protocol):
    """A login from TRACE's web page, for providers that offer one (Claude Code). One attempt
    at a time; starting again ends the one before."""

    def start(self, now: datetime) -> LoginAttempt:
        """LoginError if the provider gives no link."""
        ...

    def attempt(self, now: datetime) -> LoginAttempt | None:
        """The attempt in progress; None if there is none or it has run out."""
        ...

    def finish(self, code: str) -> None:
        """Hands over the code the teacher pasted. LoginError if there is no attempt or the
        code isn't accepted; the attempt is over either way."""
        ...

    def cancel(self) -> None: ...

    def logout(self) -> None:
        """Ends the stored login (a token from .env is used again, if there is one)."""
        ...


Remedy = Literal["start_container", "log_in", "wait", "choose_model", "subscription", "update"]
"""What fixes a failed self-test check: start TRACE in its container, log in again, wait for
the usage window's reset, choose another model, look at the subscription, or (nothing the
teacher can do) a TRACE update."""


@dataclass(frozen=True)
class CheckResult:
    """One self-test check (M8 step 4b)."""

    id: str
    """e.g. "version", "grade": the Settings page names it."""
    passed: bool
    values: dict[str, str] = field(default_factory=dict)
    """What it found, for the Settings page's sentence (e.g. points and tokens)."""
    problem: str = ""
    """What went wrong, in the provider's own words where it gave any."""
    remedy: Remedy | None = None
    resume_at: datetime | None = None
    """For "wait": when the usage window resets."""
    report: ConnectionReport | None = None
    """What a call told about the connection, stored like after "Check connection"."""
    output: tuple[str, ...] = ()
    """The call's raw output, for the contract test (never shown)."""


class SelfTest(Protocol):
    """Checks that a provider still behaves the way TRACE relies on (the contract test's checks,
    from Settings); one check at a time, so Settings can show each as it finishes."""

    checks: tuple[str, ...]
    """In order; the paid ones only when asked for."""

    def run(self, check: str) -> CheckResult: ...


class Provider(Protocol):
    id: ProviderId
    available: bool
    """It can run here at all (Claude Code only in TRACE's container): without it there is no
    grader."""
    login: LoginFlow | None
    """None if it has no login from TRACE's web page."""

    def connection(self, settings: ProviderSettings) -> Connection: ...

    def models(self) -> ModelList:
        """The models it offers, as it lists them itself (no model is called).
        GraderUnavailableError if it can't list them."""
        ...

    def default_choice(self, listing: ModelList, task: Task) -> ModelChoice:
        """What it uses for `task` on first use. GraderUnavailableError if the list offers
        nothing for it (e.g. not logged in)."""
        ...

    def newer(self, listing: ModelList, choice: ModelChoice) -> ModelOption | None:
        """A newer model of the same kind as `choice` in the list (Opus 5.7 for Opus 5.6), or
        None. Only shown to the teacher: TRACE never switches by itself."""
        ...

    def check(self, settings: ProviderSettings, now: datetime) -> ConnectionReport:
        """One tiny call with the grading model (`settings.grading` is set)."""
        ...

    def grader(
        self,
        settings: Callable[[], ProviderSettings],
        report: Callable[[ConnectionReport], None],
        task: Task = "grading",
    ) -> GraderBackend:
        """Reads `settings` at every call (with a model chosen for `task`: grading answers, or
        preparing exercises) and passes on what each call told about the connection."""
        ...

    def self_test(self, settings: ProviderSettings, with_grading: bool) -> SelfTest | None:
        """Its self-test (free checks, plus a few small paid calls `with_grading`, which then
        use `settings.grading`); None if it has none."""
        ...
