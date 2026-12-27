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

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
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
class Limit:
    """Claude Code's last report on the subscription's usage window."""

    status: str
    """"allowed", "allowed_warning" or "rejected" (calls are refused)."""
    resets_at: datetime | None = None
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
    resets: JSONValue = info.get("resetsAt")  # Unix seconds
    return Limit(
        status=str(info.get("status") or ""),
        resets_at=datetime.fromtimestamp(resets, tz=UTC)
        if isinstance(resets, int | float)
        else None,
        using_extra_usage=info.get("isUsingOverage") is True,
    )


class ClaudeCodeBackend:
    name: str = "cli"

    def __init__(
        self,
        cli: ClaudeCli,
        choice: Callable[[], CliChoice],
        now: Callable[[], datetime] = lambda: datetime.now(tz=UTC),
    ) -> None:
        self._cli: ClaudeCli = cli
        self._choice: Callable[[], CliChoice] = choice
        """Read at every answer, so a change in Settings counts from the next answer on."""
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
        reply: GradeReply = self._reply(stream, ran, choice)
        if stream.limit is not None and stream.limit.using_extra_usage:
            self._extra_usage(stream.limit, choice)
        return reply

    def _check_version(self) -> None:
        """Runs only the CLI version pinned in TRACE's image (build plan §3.9)."""
        status: ClaudeCliStatus = self._cli.status()
        if status.version is None:
            raise GraderUnavailableError("Claude Code doesn't run in TRACE's container")
        if status.version != status.expected_version:
            raise GraderUnavailableError(
                f"Claude Code {status.version} is installed, but TRACE was built and tested "
                f"with {status.expected_version}"
            )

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
