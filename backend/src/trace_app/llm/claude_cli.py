"""The Claude Code CLI in TRACE's Docker image: how it's run, its version and login, and the
models it offers.

TRACE only ever runs the CLI from its own image (build plan §3.9), never the laptop's.
"""

import contextlib
import os
import re
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import IO, Final, Literal

from pydantic import BaseModel, Field, ValidationError

from trace_app.domain.json import JSONValue, parse_json_object
from trace_app.llm.backend import GraderError, GraderUnavailableError, ModelOption
from trace_app.llm.provider import ListedFrom, ModelList, Task

EFFORTS: Final[dict[Task, str]] = {"grading": "medium", "preparing": "high"}
"""Chosen on first use (decided with the teacher, 28.12.2026): grading at medium effort, which
grades about as well as high in the benchmarks; preparing exercises (few calls) at high."""

STATUS_TIMEOUT_SECONDS: Final[float] = 20
LIST_TIMEOUT_SECONDS: Final[float] = 30

ISOLATION: Final[tuple[str, ...]] = (
    "--tools",
    "",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--no-session-persistence",
    "--safe-mode",
)
"""No tools (only the one it hands its result back with), no MCP servers, no slash commands,
no saved session, and none of the config volume's customizations (CLAUDE.md, hooks,
plugins, skills): nothing but TRACE's prompt steers it (spec §7.5)."""

STREAM_JSON: Final[tuple[str, ...]] = (
    "-p",
    "--input-format",
    "stream-json",
    "--output-format",
    "stream-json",
    "--verbose",
)
"""One JSON message per line in, one event per line out."""

API_KEYS: Final[frozenset[str]] = frozenset({"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"})
"""Never passed on: with one of them, Claude Code would bill the API instead of the teacher's
subscription (spec §7.5). The API is a backend of its own."""

TOKEN: Final[str] = "CLAUDE_CODE_OAUTH_TOKEN"
"""The token from `claude setup-token` in .env. Claude Code prefers it to a stored login, so
TRACE hides it while there is one: the login from TRACE's web page wins (decided with the
teacher, 27.12.2026)."""


def claude_environment(hide: frozenset[str] = frozenset()) -> dict[str, str]:
    """TRACE's environment for `claude`, without the API keys and the names in `hide`."""
    return {name: value for name, value in os.environ.items() if name not in API_KEYS | hide}


@dataclass(frozen=True)
class Ran:
    """What one run of `claude` printed."""

    lines: list[str]
    """Its output lines, up to where it ended or was stopped."""
    stderr: str
    returncode: int
    timed_out: bool = False
    stopped: bool = False
    """The caller stopped it (`on_line` returned True)."""


type OnLine = Callable[[str], bool]
"""Gets each output line as it's printed; True stops the run there."""

type Runner = Callable[[Sequence[str], str, float, OnLine, frozenset[str]], Ran]
"""Runs `claude` with these arguments in an empty temporary folder, writes the text to its
input, hands each output line to `on_line`, and ends it after the timeout (seconds); the
environment variables named last are left out (besides the API keys). OSError if `claude`
doesn't start."""


_running: Final[set[subprocess.Popen[str]]] = set()
_running_lock = threading.Lock()


def end_running_claude(timeout: float = 5) -> None:
    """Ends every `run_claude` call, while TRACE stops: the program doesn't end before the
    threads that wait for them. Again and again until they're gone: a child started just as its
    group was ended can miss the signal, and the call would wait for it."""
    give_up: float = time.monotonic() + timeout
    while time.monotonic() < give_up:
        with _running_lock:
            if not _running:
                return
            for process in _running:
                _end(process)
        time.sleep(0.05)


def run_claude(
    args: Sequence[str],
    stdin: str,
    timeout: float,
    on_line: OnLine,
    hide: frozenset[str] = frozenset(),
    environment: Mapping[str, str] | None = None,
) -> Ran:
    """`Runner`; with an `environment` of its own instead of TRACE's (the API keys are left
    out all the same)."""
    environment = (
        claude_environment(hide)
        if environment is None
        else {name: value for name, value in environment.items() if name not in API_KEYS}
    )
    with tempfile.TemporaryDirectory(prefix="trace-claude-") as empty:
        process: subprocess.Popen[str] = subprocess.Popen(
            args=["claude", *args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=empty,
            env=environment,
            start_new_session=True,  # a group of its own: ending it ends what it started too
        )
        with _running_lock:
            _running.add(process)
        expired = threading.Event()

        def expire() -> None:
            expired.set()
            _end(process)

        timer = threading.Timer(interval=timeout, function=expire)
        stderr: list[str] = []
        # Input and error output in threads of their own: a full pipe would block the CLI.
        writer = threading.Thread(target=_write, args=(process.stdin, stdin), daemon=True)
        reader = threading.Thread(target=_read, args=(process.stderr, stderr), daemon=True)
        timer.start()
        writer.start()
        reader.start()
        lines: list[str] = []
        stopped: bool = False
        assert process.stdout is not None  # stdout=PIPE
        try:
            for line in process.stdout:
                lines.append(line)
                if on_line(line):
                    stopped = True
                    _end(process)
                    break
        finally:
            timer.cancel()
            _end(process)  # what's left of a stopped run, or stray children of a finished one
            returncode: int = process.wait()
            # A child started just as the group was ended can miss the signal and keep the
            # pipes open; the group (and its id) lives on until its last member ends.
            _end(process)
            with _running_lock:
                _running.discard(process)
            writer.join(timeout=5)
            reader.join(timeout=5)
            process.stdout.close()  # the threads close their own pipes
    return Ran(
        lines=lines,
        stderr="".join(stderr),
        returncode=returncode,
        timed_out=expired.is_set(),
        stopped=stopped,
    )


def _end(process: subprocess.Popen[str]) -> None:
    # Already ended: no such group, or on macOS "not permitted" while only zombies remain.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)


def _write(pipe: IO[str] | None, text: str) -> None:
    if pipe is None:
        return
    try:
        with pipe:
            pipe.write(text)
    except OSError:
        pass  # it ended early (e.g. a wrong argument): its output says why


def _read(pipe: IO[str] | None, into: list[str]) -> None:
    if pipe is not None:
        with pipe:
            into.append(pipe.read())


def _all_lines(_line: str) -> bool:
    return False


class AuthStatus(BaseModel):
    """What TRACE reads from `claude auth status --json`. Other fields (email, organization)
    are dropped here and never stored or shown."""

    logged_in: bool = Field(default=False, validation_alias="loggedIn")
    auth_method: str | None = Field(default=None, validation_alias="authMethod")
    login_expires_at: datetime | None = Field(default=None, validation_alias="loginExpiresAt")


class ClaudeCliStatus(BaseModel):
    version: str | None
    """Installed version, None if `claude` does not run."""
    expected_version: str
    """Version pinned in the Dockerfile."""
    logged_in: bool
    """What Claude Code says. With a token it says so for any token, even an invalid one:
    only a call shows whether it works."""
    credentials: Literal["login", "token", "none"]
    """"login": a stored login (from TRACE's web page), which wins over the token; "token":
    the token from .env."""
    auth_method: str | None
    """How the CLI is logged in (e.g. "claude.ai"). Never the account's email or organization."""
    login_expires_at: datetime | None
    """Only for a stored login; a token's expiry is known to nobody but the teacher."""


class ClaudeCli:
    """The installed CLI. Its status is remembered for a minute (the frontend asks every
    10 s), a logged-in model list for ten; a login or logout forgets both.

    Its model list (tested 27.12.2026): with a stored login it names the account's models by
    their full ids ("account"). With a token (`claude setup-token`) Claude Code can't see the
    account and lists only the models built into its version ("built_in"; Opus and Sonnet 5.6
    since 2.1.354), although newer ones work too. Not logged in, the same models ("none")."""

    def __init__(
        self,
        expected_version: str,
        run: Runner = run_claude,
        cache_seconds: float = 60,
        models_cache_seconds: float = 600,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.expected_version: str = expected_version
        self._runner: Runner = run
        self._cache_seconds: float = cache_seconds
        self._models_cache_seconds: float = models_cache_seconds
        self._environ: Mapping[str, str] = os.environ if environ is None else environ
        self._cached: tuple[float, ClaudeCliStatus] | None = None
        self._cached_models: tuple[float, ModelList] | None = None

    @property
    def runner(self) -> Runner:
        return self._runner

    @property
    def environ(self) -> Mapping[str, str]:
        return self._environ

    def run(self, args: Sequence[str], stdin: str, timeout: float, on_line: OnLine) -> Ran:
        """Runs `claude` (see `Runner`), with the token hidden while there is a stored login."""
        hide: frozenset[str] = (
            frozenset({TOKEN}) if self.status().credentials == "login" else frozenset()
        )
        return self._runner(args, stdin, timeout, on_line, hide)

    def forget(self) -> None:
        """After a login or logout: the next status and model list are asked again."""
        self._cached = None
        self._cached_models = None

    def logout(self) -> None:
        """Ends the stored login; the token from .env (if any) is used again. GraderError if
        Claude Code refuses."""
        try:
            ran: Ran = self._runner(
                ["auth", "logout"], "", STATUS_TIMEOUT_SECONDS, _all_lines, frozenset({TOKEN})
            )
        except OSError as error:
            raise GraderUnavailableError(f"Claude Code doesn't start: {error}") from error
        finally:
            self.forget()
        if ran.returncode != 0 or ran.timed_out:
            raise GraderError(
                "Claude Code didn't log out: " + ("".join(ran.lines) + ran.stderr).strip()[-300:]
            )

    def status(self) -> ClaudeCliStatus:
        now: float = time.monotonic()
        if self._cached is not None and now - self._cached[0] < self._cache_seconds:
            return self._cached[1]
        status: ClaudeCliStatus = self._read_status()
        self._cached = (now, status)
        return status

    def models(self) -> ModelList:
        """The models Claude Code offers, as it lists them itself (no model is called).
        GraderUnavailableError if it doesn't run."""
        now: float = time.monotonic()
        if (
            self._cached_models is not None
            and now - self._cached_models[0] < self._models_cache_seconds
        ):
            return self._cached_models[1]
        try:
            ran: Ran = self.run(
                [*STREAM_JSON, *ISOLATION], _INITIALIZE, LIST_TIMEOUT_SECONDS, _all_lines
            )
        except OSError as error:
            raise GraderUnavailableError(f"Claude Code doesn't start: {error}") from error
        listing: ModelList | None = read_models(ran.lines)
        if listing is None:
            raise GraderUnavailableError(
                "Claude Code didn't list its models: " + (ran.stderr.strip()[-300:] or "no answer")
            )
        if listing.signed_in:
            self._cached_models = (now, listing)
        return listing

    def _text(self, args: list[str], hide: frozenset[str] = frozenset()) -> str | None:
        try:
            ran: Ran = self._runner(args, "", STATUS_TIMEOUT_SECONDS, _all_lines, hide)
        except OSError:
            return None
        if ran.returncode != 0 or ran.timed_out:
            return None
        return "".join(ran.lines) or None

    def _read_status(self) -> ClaudeCliStatus:
        answer: str = self._text(["--version"]) or ""  # "2.1.358 (Claude Code)"
        version: str | None = answer.split()[0] if answer.strip() else None
        auth: AuthStatus = AuthStatus()
        credentials: Literal["login", "token", "none"] = "none"
        if version is not None:
            # A stored login first: asked without the token, which would hide it.
            auth = self._read_auth(hide=frozenset({TOKEN}))
            if auth.logged_in:
                credentials = "login"
            elif bool(self._environ.get(TOKEN)):  # set, and not empty
                auth = self._read_auth()
                credentials = "token" if auth.logged_in else "none"
        return ClaudeCliStatus(
            version=version,
            expected_version=self.expected_version,
            logged_in=auth.logged_in,
            credentials=credentials,
            auth_method=auth.auth_method,
            login_expires_at=auth.login_expires_at,
        )

    def _read_auth(self, hide: frozenset[str] = frozenset()) -> AuthStatus:
        try:
            return AuthStatus.model_validate_json(
                json_data=self._text(["auth", "status", "--json"], hide) or ""
            )
        except ValidationError:
            return AuthStatus()  # no or unreadable answer: treat as not logged in


_INITIALIZE: Final[str] = (
    '{"type":"control_request","request_id":"models","request":{"subtype":"initialize"}}\n'
)
"""Asks Claude Code for its settings, models included, the way the Agent SDK does; no model
is called."""


def read_models(lines: Sequence[str]) -> ModelList | None:
    """The model list from Claude Code's answer to `_INITIALIZE`; None if there is none. Of the
    account it keeps only whether it has a plan or a token: email and organization are dropped
    unread."""
    for line in lines:
        event: dict[str, JSONValue] | None = parse_json_object(line)
        if event is None or event.get("type") != "control_response":
            continue
        outer: JSONValue = event.get("response")
        if not isinstance(outer, dict):
            return None
        inner: JSONValue = outer.get("response", outer)
        if not isinstance(inner, dict):
            return None
        entries: JSONValue = inner.get("models")
        if not isinstance(entries, list):
            return None
        return ModelList(models=_options(entries), source=_listed_from(inner, entries))
    return None


def _listed_from(answer: dict[str, JSONValue], entries: list[JSONValue]) -> ListedFrom:
    account: JSONValue = answer.get("account")
    if not isinstance(account, dict):
        account = {}
    full_ids: bool = any(
        isinstance(entry, dict) and str(entry.get("value", "")).startswith("claude-")
        for entry in entries
    )
    if account.get("subscriptionType") is not None or full_ids:
        return "account"
    if account.get("tokenSource") not in {None, "none"}:  # e.g. "CLAUDE_CODE_OAUTH_TOKEN"
        return "built_in"
    return "none"


def _options(entries: JSONValue) -> list[ModelOption]:
    options: dict[str, ModelOption] = {}
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or entry.get("value") == "default":
            continue  # "default" only repeats one of the others
        model: JSONValue = entry.get("resolvedModel") or entry.get("value")
        if not isinstance(model, str) or model in options:
            continue  # a short name ("opus") and its model are one option
        efforts: JSONValue = entry.get("supportedEffortLevels")
        options[model] = ModelOption(
            id=model,
            label=str(entry.get("displayName") or model),
            description=str(entry.get("description") or ""),
            efforts=tuple(str(level) for level in efforts) if isinstance(efforts, list) else (),
            older=entry.get("overflow") is True,
        )
    return list(options.values())


_CLAUDE_MODEL: Final[re.Pattern[str]] = re.compile(
    r"^claude-(?P<family>[a-z]+)-(?P<major>\d+)(?:-(?P<minor>\d{1,2}))?(?:-\d{8})?$"
)


def newest(options: Sequence[ModelOption], family: str) -> ModelOption | None:
    """The newest model of a family ("opus", "sonnet"), by the version in its id:
    claude-opus-5-6 is newer than claude-opus-5-5 and claude-opus-5."""
    found: list[tuple[tuple[int, int], ModelOption]] = []
    for option in options:
        kind: tuple[str, tuple[int, int]] | None = model_kind(option.id)
        if kind is not None and kind[0] == family:
            found.append((kind[1], option))
    return max(found, key=lambda pair: pair[0])[1] if found else None


def model_kind(model: str) -> tuple[str, tuple[int, int]] | None:
    """A Claude model's family and version: claude-opus-5-6 is ("opus", (5, 6)),
    claude-haiku-4-5-20251001 is ("haiku", (4, 5)). None for any other name."""
    match: re.Match[str] | None = _CLAUDE_MODEL.match(model)
    if match is None:
        return None
    return str(match["family"]), (int(match["major"]), int(match["minor"] or 0))
