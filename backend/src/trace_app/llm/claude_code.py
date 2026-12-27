"""Grading with Claude Code under the teacher's own subscription (spec §7.5, build plan §3.8).

One `claude -p` run per answer, in an empty folder, with no tools: the request goes in as one
JSON message (texts and the answer's pictures), the result comes back through Claude Code's
`StructuredOutput` tool, checked against the request's JSON schema. TRACE reads the output
while it's printed, so a refused call (usage limit) is stopped at once instead of waiting.

What TRACE does with each outcome:
- a result: returned; checked by `domain.grading` like every backend's;
- the usage limit: `UsageLimitError` until the reset time Claude Code reports, so the run
  pauses; also after a call that used paid extra usage, unless the teacher allows it;
- not logged in, no subscription, a model the account can't use, the wrong CLI version:
  `GraderUnavailableError`, the run stops (no answer could be graded);
- anything else (timeout, a server error, no result, another tool): `GraderError`, the
  answer is tried once more, then graded by hand.
"""

import contextlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Final

from trace_app.domain.json import JSONObject, JSONValue, parse_json_object
from trace_app.llm.backend import (
    Block,
    GradeReply,
    GradeRequest,
    GraderError,
    GraderUnavailableError,
    ImageBlock,
    TextBlock,
    Usage,
    UsageLimitError,
)
from trace_app.llm.claude_cli import ISOLATION, STREAM_JSON, ClaudeCli, ClaudeCliStatus, Ran

logger: logging.Logger = logging.getLogger(name=__name__)

TIMEOUT_SECONDS: Final[float] = 300
"""One answer took 7 s in tests (Opus, effort high); five minutes means something is stuck."""
NO_RESET_TIME_WAIT: Final[timedelta] = timedelta(minutes=30)
"""How long a run pauses at a usage limit when Claude Code reports no reset time."""
RESULT_TOOL: Final[str] = "StructuredOutput"

UNAVAILABLE: Final[frozenset[str]] = frozenset(
    {"authentication_failed", "billing_error", "model_not_found"}
)
"""Error kinds after which no answer could be graded: the run stops with Claude Code's
message instead of flagging every answer."""
USAGE_LIMIT: Final[str] = "rate_limit"


@dataclass(frozen=True)
class CliChoice:
    """What the teacher chose for Claude Code (Settings), read at every answer."""

    model: str
    effort: str | None = None
    allow_extra_usage: bool = False
    """Go on with paid extra usage when the subscription's window is used up."""


@dataclass(frozen=True)
class UsageWindow:
    """One of the subscription's usage windows, as a call reported it."""

    used: float
    """The share used: 0.37 is 37 %; above 1 when usage legitimately ran past it."""
    resets_at: datetime | None = None


@dataclass(frozen=True)
class Limit:
    """Claude Code's last report on the subscription's usage."""

    status: str
    """"allowed", "allowed_warning" or "rejected" (calls are refused)."""
    resets_at: datetime | None = None
    """When the limiting window resets."""
    using_extra_usage: bool = False
    five_hour: UsageWindow | None = None
    seven_day: UsageWindow | None = None


@dataclass(frozen=True)
class CliReport:
    """What the last call told about the connection: stored after every grading call and
    every check, and shown in Settings (spec §7.5). A token login can't be checked without a
    call: `claude auth status` says "logged in" for any token and knows no expiry date."""

    checked_at: datetime
    problem: str | None = None
    """Why no answer could be graded (not logged in, an invalid token, a model the account
    can't use, the wrong version); None if Claude Code answered."""
    credential_expires_at: datetime | None = None
    five_hour: UsageWindow | None = None
    seven_day: UsageWindow | None = None
    using_extra_usage: bool = False


@dataclass
class Stream:
    """What TRACE reads from Claude Code's output, line by line."""

    model: str | None = None
    """The model that answered (its last real message)."""
    error: str | None = None
    """The error kind Claude Code reports, e.g. "authentication_failed"."""
    other_tools: list[str] = field(default_factory=list)
    limit: Limit | None = None
    result: JSONObject | None = None

    def read(self, line: str) -> bool:
        """Reads one output line; True when the call is refused and can be stopped."""
        event: JSONObject | None = parse_json_object(line)
        if event is None:
            return False
        match event.get("type"):
            case "assistant":
                self._assistant(event)
            case "rate_limit_event":
                self.limit = _limit(event.get("rate_limit_info"))
                return self.limit is not None and self.limit.status == "rejected"
            case "result":
                self.result = event
            case _:
                pass  # its start, thinking progress, the tool's reply: nothing to read
        return False

    def _assistant(self, event: JSONObject) -> None:
        error: JSONValue = event.get("error")
        if isinstance(error, str):
            self.error = error
        message: JSONValue = event.get("message")
        if not isinstance(message, dict):
            return
        model: JSONValue = message.get("model")
        if isinstance(model, str) and not model.startswith("<"):  # "<synthetic>": an error
            self.model = model
        content: JSONValue = message.get("content")
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                name: JSONValue = block.get("name")
                if name != RESULT_TOOL:
                    self.other_tools.append(str(name))


def _limit(info: JSONValue) -> Limit | None:
    if not isinstance(info, dict):
        return None
    windows: JSONValue = info.get("unifiedWindows")
    return Limit(
        status=str(info.get("status") or ""),
        resets_at=_unix_time(info.get("resetsAt")),
        using_extra_usage=info.get("isUsingOverage") is True,
        five_hour=_window(windows.get("five_hour")) if isinstance(windows, dict) else None,
        seven_day=_window(windows.get("seven_day")) if isinstance(windows, dict) else None,
    )


def _window(value: JSONValue) -> UsageWindow | None:
    if not isinstance(value, dict) or not isinstance(value.get("utilization"), int | float):
        return None
    used: JSONValue = value["utilization"]
    assert isinstance(used, int | float)
    return UsageWindow(used=float(used), resets_at=_unix_time(value.get("resetsAt")))


def _unix_time(value: JSONValue) -> datetime | None:
    return datetime.fromtimestamp(value, tz=UTC) if isinstance(value, int | float) else None


def _iso_time(value: JSONValue) -> datetime | None:
    if not isinstance(value, str):
        return None
    with contextlib.suppress(ValueError):
        return datetime.fromisoformat(value)
    return None


def _report(stream: Stream, ran: Ran, now: datetime) -> CliReport | None:
    """What a call told about the connection; None if it told nothing (e.g. no answer in
    time)."""
    if stream.error in UNAVAILABLE:
        return CliReport(checked_at=now, problem=_message_text(stream, ran))
    if stream.result is None and stream.limit is None:
        return None
    limit: Limit | None = stream.limit
    return CliReport(
        checked_at=now,
        credential_expires_at=_iso_time(stream.result.get("credential_expires_at"))
        if stream.result is not None
        else None,
        five_hour=limit.five_hour if limit is not None else None,
        seven_day=limit.seven_day if limit is not None else None,
        using_extra_usage=limit is not None and limit.using_extra_usage,
    )


class ClaudeCodeBackend:
    name: str = "cli"

    def __init__(
        self,
        cli: ClaudeCli,
        choice: Callable[[], CliChoice],
        report: Callable[[CliReport], None] = lambda _report: None,
        now: Callable[[], datetime] = lambda: datetime.now(tz=UTC),
    ) -> None:
        self._cli: ClaudeCli = cli
        self._choice: Callable[[], CliChoice] = choice
        """Read at every answer, so a change in Settings counts from the next answer on."""
        self._report: Callable[[CliReport], None] = report
        """Gets what each call told about the connection (Settings)."""
        self._now: Callable[[], datetime] = now
        self._paused_until: datetime | None = None
        """Set after a call used paid extra usage the teacher doesn't allow."""

    def grade(self, request: GradeRequest) -> GradeReply:
        self._check_version()
        choice: CliChoice = self._choice()
        if (
            self._paused_until is not None
            and self._now() < self._paused_until
            and not choice.allow_extra_usage
        ):
            raise UsageLimitError(resume_after=self._paused_until)
        args: list[str] = [
            *STREAM_JSON,
            "--json-schema",
            json.dumps(request.schema),
            "--system-prompt",
            request.system,
            *ISOLATION,
            "--model",
            choice.model,
        ]
        if choice.effort is not None:
            args += ["--effort", choice.effort]
        stream = Stream()
        try:
            ran: Ran = self._cli.run(args, _message(request), TIMEOUT_SECONDS, stream.read)
        except OSError as error:
            raise GraderUnavailableError(f"Claude Code doesn't start: {error}") from error
        report: CliReport | None = _report(stream, ran, self._now())
        if report is not None:
            self._pass_on(report)
        reply: GradeReply = self._reply(stream, ran, choice)
        if stream.limit is not None and stream.limit.using_extra_usage:
            self._extra_usage(stream.limit, choice)
        return reply

    def _check_version(self) -> None:
        problem: str | None = version_problem(self._cli.status())
        if problem is not None:
            raise GraderUnavailableError(problem)

    def _pass_on(self, report: CliReport) -> None:
        try:
            self._report(report)
        except Exception:  # only shown in Settings: never fail a grade over it
            logger.exception("Couldn't store what Claude Code reported")

    def _reply(self, stream: Stream, ran: Ran, choice: CliChoice) -> GradeReply:
        raw: str = "".join(ran.lines)
        message: str = _message_text(stream, ran)
        if (stream.limit is not None and stream.limit.status == "rejected") or (
            stream.error == USAGE_LIMIT
        ):
            raise UsageLimitError(resume_after=self._resume_after(stream.limit))
        if stream.error in UNAVAILABLE:
            raise GraderUnavailableError(message)
        if ran.timed_out:
            raise GraderError(f"No answer within {TIMEOUT_SECONDS:.0f} s", raw=raw)
        result: JSONObject | None = stream.result
        if result is None:
            raise GraderError(f"Claude Code ended without a result: {message}", raw=raw)
        if stream.other_tools:
            raise GraderError(
                "Claude Code used a tool TRACE doesn't allow: " + ", ".join(stream.other_tools),
                raw=raw,
            )
        if result.get("is_error") is True:
            raise GraderError(message, raw=raw)
        output: JSONValue = result.get("structured_output")
        if output is None:
            raise GraderError("Claude Code returned no structured result", raw=raw)
        return GradeReply(
            output=output, raw=raw, model=stream.model or choice.model, usage=_usage(result)
        )

    def _resume_after(self, limit: Limit | None) -> datetime:
        if limit is not None and limit.resets_at is not None:
            return limit.resets_at
        return self._now() + NO_RESET_TIME_WAIT

    def _extra_usage(self, limit: Limit, choice: CliChoice) -> None:
        if choice.allow_extra_usage:
            return
        self._paused_until = self._resume_after(limit)
        logger.info(
            "Claude Code used paid extra usage: grading pauses until %s",
            self._paused_until.isoformat(),
        )


def version_problem(status: ClaudeCliStatus) -> str | None:
    """TRACE runs only the CLI version pinned in its image (build plan §3.9)."""
    if status.version is None:
        return "Claude Code doesn't run in TRACE's container"
    if status.version != status.expected_version:
        return (
            f"Claude Code {status.version} is installed, but TRACE was built and tested with "
            f"{status.expected_version}"
        )
    return None


CHECK_TIMEOUT_SECONDS: Final[float] = 60
_CHECK_PROMPT: Final[str] = "Answer with the single word OK."
_CHECK_MESSAGE: Final[str] = (
    '{"type":"user","message":{"role":"user","content":[{"type":"text","text":"OK?"}]}}\n'
)


def check_connection(cli: ClaudeCli, choice: CliChoice, now: datetime) -> CliReport:
    """One tiny call (a few dozen tokens, effort low) with the grading model: does the login
    work, may the account use the model, when does the login expire, how full is the usage
    window."""
    problem: str | None = version_problem(cli.status())
    if problem is not None:
        return CliReport(checked_at=now, problem=problem)
    args: list[str] = [*STREAM_JSON, "--system-prompt", _CHECK_PROMPT, *ISOLATION]
    args += ["--model", choice.model]
    if choice.effort is not None:
        args += ["--effort", "low"]
    stream = Stream()
    try:
        ran: Ran = cli.run(args, _CHECK_MESSAGE, CHECK_TIMEOUT_SECONDS, stream.read)
    except OSError as error:
        return CliReport(checked_at=now, problem=f"Claude Code doesn't start: {error}")
    report: CliReport | None = _report(stream, ran, now)
    if ran.timed_out:
        return CliReport(checked_at=now, problem=f"No answer within {CHECK_TIMEOUT_SECONDS:.0f} s")
    if report is None:
        return CliReport(
            checked_at=now,
            problem=f"Claude Code ended without a result: {_message_text(stream, ran)}",
        )
    refused: bool = stream.limit is not None and stream.limit.status == "rejected"
    failed: bool = stream.result is not None and stream.result.get("is_error") is True
    if report.problem is None and failed and not refused and stream.error != USAGE_LIMIT:
        return replace(report, problem=_message_text(stream, ran))
    return report


def _message(request: GradeRequest) -> str:
    """The request as one JSON line on Claude Code's input: the exercise's blocks, then the
    answer's."""
    content: list[JSONValue] = [_block(block) for block in (*request.exercise, *request.answer)]
    message: JSONObject = {"type": "user", "message": {"role": "user", "content": content}}
    return json.dumps(message, ensure_ascii=False) + "\n"


def _block(block: Block) -> JSONObject:
    match block:
        case TextBlock(text=text):
            return {"type": "text", "text": text}
        case ImageBlock(media_type=media_type):
            return {
                "type": "image",
                "source": {"type": "base64", "media_type": media_type, "data": block.base64()},
            }


def _message_text(stream: Stream, ran: Ran) -> str:
    """Claude Code's own words on what happened, e.g. "Not logged in · Please run /login"."""
    if stream.result is not None and isinstance(stream.result.get("result"), str):
        text: str = str(stream.result["result"]).strip()
        if text:
            return text[:500]
    return ran.stderr.strip()[-500:] or f"exit code {ran.returncode}"


def _usage(result: JSONObject) -> Usage:
    usage: JSONValue = result.get("usage")
    if not isinstance(usage, dict):
        return Usage()

    def count(key: str) -> int:
        value: JSONValue = usage.get(key)
        return value if isinstance(value, int) else 0

    # No cost: a subscription has no price per call (its "total_cost_usd" is the API's list
    # price, kept in the raw output).
    return Usage(
        input_tokens=count("input_tokens"),
        output_tokens=count("output_tokens"),
        cache_read_tokens=count("cache_read_input_tokens"),
        cache_write_tokens=count("cache_creation_input_tokens"),
    )
