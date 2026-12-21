"""Status of the Claude Code CLI in TRACE's Docker image: installed version and login.

TRACE only ever runs the CLI from its own image (build plan §3.9), never the laptop's.
"""

import subprocess
import time
from collections.abc import Callable
from datetime import datetime
from typing import LiteralString

from pydantic import BaseModel, Field, ValidationError

type Runner = Callable[[list[str]], str | None]
"""Runs `claude` with the given arguments and returns its output, or None if it failed."""

TIMEOUT_SECONDS = 20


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


def run_claude(args: list[str]) -> str | None:
    try:
        result: subprocess.CompletedProcess[str] = subprocess.run(
            args=["claude", *args],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except OSError, subprocess.TimeoutExpired:
        return None
    return result.stdout or None


class ClaudeCli:
    """Reads the CLI's status and remembers it for a minute (the frontend asks every 10 s)."""

    def __init__(
        self,
        expected_version: str,
        run: Runner = run_claude,
        cache_seconds: float = 60,
    ) -> None:
        self._expected_version: str = expected_version
        self._run: Runner = run
        self._cache_seconds: float = cache_seconds
        self._cached: tuple[float, ClaudeCliStatus] | None = None

    def status(self) -> ClaudeCliStatus:
        now: float = time.monotonic()
        if self._cached is not None and now - self._cached[0] < self._cache_seconds:
            return self._cached[1]
        status: ClaudeCliStatus = self._read_status()
        self._cached: tuple[float, ClaudeCliStatus] = (now, status)
        return status

    def _read_status(self) -> ClaudeCliStatus:
        version_words: list[str] | list[LiteralString] = (
            self._run(["--version"]) or ""
        ).split()  # "2.1.346 (Claude Code)"
        version: str | None = version_words[0] if version_words else None
        auth: AuthStatus = self._read_auth() if version is not None else AuthStatus()
        return ClaudeCliStatus(
            version=version,
            expected_version=self._expected_version,
            logged_in=auth.logged_in,
            auth_method=auth.auth_method,
            login_expires_at=auth.login_expires_at,
        )

    def _read_auth(self) -> AuthStatus:
        try:
            return AuthStatus.model_validate_json(
                json_data=self._run(["auth", "status", "--json"]) or ""
            )
        except ValidationError:
            return AuthStatus()  # no or unreadable answer: treat as not logged in
