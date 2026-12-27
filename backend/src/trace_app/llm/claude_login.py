"""Logging Claude Code in from TRACE's web page (build plan M8 step 2b), so that no terminal and
no .env are needed, also for colleagues.

`claude auth login --claudeai` needs no browser in the container: it prints a claude.ai link
and waits ("Paste code here if prompted > "). The teacher opens the link, logs in on claude.ai
and pastes the code shown there into TRACE, which hands it on. Claude Code keeps the login in
its config volume, so it survives restarts. A wrong code ends the attempt with Claude Code's
message, e.g. "Couldn't log in: That code wasn't accepted. …" (all tested 27.12.2026).
"""

import contextlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final
from urllib.parse import parse_qs, urlsplit

from trace_app.llm.claude_cli import TOKEN, ClaudeCli, claude_environment
from trace_app.llm.provider import LoginAttempt, LoginError

COMMAND: Final[tuple[str, ...]] = ("claude", "auth", "login", "--claudeai")
LINK_TIMEOUT_SECONDS: Final[float] = 30
"""Until the link is printed (about 1 s in tests)."""
CODE_TIMEOUT_SECONDS: Final[float] = 60
"""Until Claude Code has checked the pasted code."""
LIFETIME: Final[timedelta] = timedelta(minutes=10)
"""How long an attempt waits for its code; then it's ended and a new one starts."""

_LINK: Final[re.Pattern[str]] = re.compile(r"https://\S+")
_PROMPT: Final[str] = "Paste code here"
_ESCAPES: Final[re.Pattern[str]] = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07")
"""Terminal colors and links in Claude Code's output."""


@dataclass
class _Running:
    process: subprocess.Popen[bytes]
    folder: str
    attempt: LoginAttempt
    output: list[str]
    """What Claude Code printed, as it came."""
    changed: threading.Condition


class ClaudeLogin:
    """One attempt at a time; starting again ends the one before."""

    def __init__(
        self,
        cli: ClaudeCli,
        command: Sequence[str] = COMMAND,
        link_timeout: float = LINK_TIMEOUT_SECONDS,
        code_timeout: float = CODE_TIMEOUT_SECONDS,
    ) -> None:
        self._cli: ClaudeCli = cli
        self._command: tuple[str, ...] = tuple(command)
        self._link_timeout: float = link_timeout
        self._code_timeout: float = code_timeout
        self._lock = threading.Lock()
        self._running: _Running | None = None

    def start(self, now: datetime) -> LoginAttempt:
        with self._lock:
            self._end()
            folder: str = tempfile.mkdtemp(prefix="trace-claude-login-")
            try:
                process: subprocess.Popen[bytes] = subprocess.Popen(
                    args=self._command,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    cwd=folder,
                    env=claude_environment(hide=frozenset({TOKEN})),
                    start_new_session=True,
                )
            except OSError as error:
                shutil.rmtree(folder, ignore_errors=True)
                raise LoginError(f"Claude Code doesn't start: {error}") from error
            changed = threading.Condition()
            output: list[str] = []
            threading.Thread(target=_read, args=(process, output, changed), daemon=True).start()
            _wait(
                changed,
                lambda: _link(output) is not None or process.poll() is not None,
                self._link_timeout,
            )
            url: str | None = _link(output)
            if url is None:
                _stop(process, folder)
                raise LoginError(_said(output) or "Claude Code gave no link to log in")
            attempt = LoginAttempt(url=url, started_at=now, expires_at=now + LIFETIME)
            self._running = _Running(process, folder, attempt, output, changed)
            return attempt

    def attempt(self, now: datetime) -> LoginAttempt | None:
        with self._lock:
            running: _Running | None = self._running
            if running is None:
                return None
            if now >= running.attempt.expires_at or running.process.poll() is not None:
                self._end()
                return None
            return running.attempt

    def finish(self, code: str) -> None:
        with self._lock:
            running: _Running | None = self._running
            if running is None or running.process.poll() is not None:
                self._end()
                raise LoginError("This login attempt has ended: start again for a new link")
            pasted: str = pasted_code(code)
            if not pasted:
                raise LoginError("Paste the code that claude.ai shows after logging in")
            asked: int = len("".join(running.output))
            try:
                assert running.process.stdin is not None  # stdin=PIPE
                running.process.stdin.write((pasted + "\n").encode())
                running.process.stdin.close()
            except OSError:
                pass  # it ended meanwhile: its output says why
            _wait(running.changed, lambda: running.process.poll() is not None, self._code_timeout)
            ended: int | None = running.process.poll()
            answer: str = _said(["".join(running.output)[asked:]])
            self._end()
            self._cli.forget()
            if ended != 0:
                raise LoginError(answer or "Claude Code didn't confirm the login in time")

    def cancel(self) -> None:
        with self._lock:
            self._end()

    def logout(self) -> None:
        with self._lock:
            self._end()
        self._cli.logout()

    def _end(self) -> None:
        if self._running is not None:
            _stop(self._running.process, self._running.folder)
            self._running = None


def pasted_code(text: str) -> str:
    """The code as Claude Code expects it. claude.ai shows it as "code#state"; if the browser
    landed on a callback link instead, the code and state are taken from that link."""
    text = text.strip()
    if text.startswith(("http://", "https://")):
        found: dict[str, list[str]] = parse_qs(urlsplit(text).query)
        if "code" in found and "state" in found:
            return f"{found['code'][0]}#{found['state'][0]}"
    return text


def _read(process: subprocess.Popen[bytes], into: list[str], changed: threading.Condition) -> None:
    """Collects the output as it comes, also the prompt, which ends without a line break."""
    pipe = process.stdout
    if pipe is None:
        return
    with pipe:
        while chunk := os.read(pipe.fileno(), 4096):
            with changed:
                into.append(chunk.decode(errors="replace"))
                changed.notify_all()
    process.wait()
    with changed:
        changed.notify_all()


def _wait(changed: threading.Condition, done: Callable[[], bool], timeout: float) -> None:
    """Until `done`, at most `timeout` seconds. Looks every 0.2 s as well: a child process of
    Claude Code may keep its output open after it ended, so no notice may come."""
    end: float = time.monotonic() + timeout
    with changed:
        while not done() and (left := end - time.monotonic()) > 0:
            changed.wait(timeout=min(left, 0.2))


def _link(output: list[str]) -> str | None:
    text: str = _ESCAPES.sub("", "".join(output))
    if _PROMPT not in text:
        return None  # the link may still be printed in parts
    found: re.Match[str] | None = _LINK.search(text)
    return found.group(0) if found is not None else None


def _said(output: list[str]) -> str:
    """Claude Code's own words, without terminal codes, the link and the prompt."""
    text: str = _ESCAPES.sub("", "".join(output))
    text = text.split(_PROMPT)[-1].split(">", 1)[-1] if _PROMPT in text else text
    lines: list[str] = [line.strip() for line in text.splitlines() if line.strip()]
    return " ".join(line for line in lines if not _LINK.search(line))[-500:]


def _stop(process: subprocess.Popen[bytes], folder: str) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(timeout=5)
    if process.stdin is not None:
        with contextlib.suppress(OSError):
            process.stdin.close()
    shutil.rmtree(folder, ignore_errors=True)
