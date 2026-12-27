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
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import IO, Final, Literal

from pydantic import BaseModel, Field, ValidationError

from trace_app.domain.json import JSONValue, parse_json_object
from trace_app.llm.backend import GraderUnavailableError, ModelOption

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

type Runner = Callable[[Sequence[str], str, float, OnLine], Ran]
"""Runs `claude` with these arguments in an empty temporary folder, writes the text to its
input, hands each output line to `on_line`, and ends it after the timeout (seconds). OSError
if `claude` doesn't start."""


def run_claude(args: Sequence[str], stdin: str, timeout: float, on_line: OnLine) -> Ran:
    environment: dict[str, str] = {
        name: value for name, value in os.environ.items() if name not in API_KEYS
    }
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
    auth_method: str | None
    """How the CLI is logged in (e.g. "claude.ai"). Never the account's email or organization."""
    login_expires_at: datetime | None


ListedFrom = Literal["account", "built_in", "none"]


@dataclass(frozen=True)
class ModelList:
    models: list[ModelOption]
    source: ListedFrom
    """"account": the models the logged-in account may use (a login with a plan; the list names
    them by their full ids). "built_in": logged in with a token (`claude setup-token`), which
    can't see the account, so Claude Code lists only its built-in short names ("opus" = Opus
    5.5 in 2.1.346), although newer models work too. "none": not logged in, the same short
    names (tested 27.12.2026)."""

    @property
    def signed_in(self) -> bool:
        return self.source != "none"


class ClaudeCli:
    """The installed CLI. Its status is remembered for a minute (the frontend asks every
    10 s), a logged-in model list for ten."""

    def __init__(
        self,
        expected_version: str,
        run: Runner = run_claude,
        cache_seconds: float = 60,
        models_cache_seconds: float = 600,
    ) -> None:
        self.expected_version: str = expected_version
        self.run: Runner = run
        self._cache_seconds: float = cache_seconds
        self._models_cache_seconds: float = models_cache_seconds
        self._cached: tuple[float, ClaudeCliStatus] | None = None
        self._cached_models: tuple[float, ModelList] | None = None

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

    def _text(self, args: list[str]) -> str | None:
        try:
            ran: Ran = self.run(args, "", STATUS_TIMEOUT_SECONDS, _all_lines)
        except OSError:
            return None
        if ran.returncode != 0 or ran.timed_out:
            return None
        return "".join(ran.lines) or None

    def _read_status(self) -> ClaudeCliStatus:
        answer: str = self._text(["--version"]) or ""  # "2.1.346 (Claude Code)"
        version: str | None = answer.split()[0] if answer.strip() else None
        auth: AuthStatus = self._read_auth() if version is not None else AuthStatus()
        return ClaudeCliStatus(
            version=version,
            expected_version=self.expected_version,
            logged_in=auth.logged_in,
            auth_method=auth.auth_method,
            login_expires_at=auth.login_expires_at,
        )

    def _read_auth(self) -> AuthStatus:
        try:
            return AuthStatus.model_validate_json(
                json_data=self._text(["auth", "status", "--json"]) or ""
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
        match: re.Match[str] | None = _CLAUDE_MODEL.match(option.id)
        if match is not None and match["family"] == family:
            found.append(((int(match["major"]), int(match["minor"] or 0)), option))
    return max(found, key=lambda pair: pair[0])[1] if found else None
