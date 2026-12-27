"""The Claude Code grader, against recorded Claude Code output (tests/fixtures/claude_cli/, made
on 27.12.2026 with Claude Code 2.1.346 and a made-up exercise and answer) and variants of it."""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from trace_app.llm.backend import (
    GradeReply,
    GradeRequest,
    GraderError,
    GraderUnavailableError,
    ImageBlock,
    TextBlock,
    UsageLimitError,
)
from trace_app.llm.claude_cli import ClaudeCli, OnLine, Ran
from trace_app.llm.claude_code import (
    ISOLATION,
    ClaudeCodeBackend,
    CliChoice,
    check_connection,
)
from trace_app.llm.provider import ConnectionReport, UsageWindow

FIXTURES: Path = Path(__file__).parents[1] / "fixtures" / "claude_cli"
RESETS: int = 1798378200  # in the recording: 27.12.2026, 16:30 Swiss time
NOW: datetime = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)

type Event = dict[str, Any]


def events(name: str) -> list[Event]:
    lines: list[str] = (FIXTURES / name).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def of_type(found: list[Event], kind: str) -> Event:
    return next(event for event in found if event["type"] == kind)


@dataclass
class FakeClaude:
    """Answers `--version` and `auth status`; every other run prints `events`, line by line,
    and stops where the grader says so."""

    events: list[Event]
    version: str | None = "2.1.346"
    """None: `claude --version` fails."""
    returncode: int = 0
    stderr: str = ""
    timed_out: bool = False
    starts: bool = True
    """False: a grading run doesn't start (OSError)."""
    runs: list[tuple[list[str], str]] = field(default_factory=list)
    read: int = 0
    """Lines the grader read in the last run."""

    def __call__(
        self,
        args: Sequence[str],
        stdin: str,
        _timeout: float,
        on_line: OnLine,
        _hide: frozenset[str] = frozenset(),
    ) -> Ran:
        if list(args) == ["--version"]:
            if self.version is None:
                return Ran(lines=[], stderr="", returncode=1)
            return Ran(lines=[f"{self.version} (Claude Code)\n"], stderr="", returncode=0)
        if list(args[:2]) == ["auth", "status"]:
            return Ran(lines=['{"loggedIn": true}\n'], stderr="", returncode=0)
        if not self.starts:
            raise FileNotFoundError("claude")
        self.runs.append((list(args), stdin))
        lines: list[str] = []
        for event in self.events:
            lines.append(json.dumps(event) + "\n")
            if on_line(lines[-1]):
                self.read = len(lines)
                return Ran(lines=lines, stderr="", returncode=-9, stopped=True)
        self.read = len(lines)
        return Ran(
            lines=lines, stderr=self.stderr, returncode=self.returncode, timed_out=self.timed_out
        )


def request() -> GradeRequest:
    return GradeRequest(
        prompt_version="grade_v1",
        system="You grade one answer.",
        exercise=(TextBlock(text="Exercise 1: declare a variable."),),
        answer=(
            TextBlock(text="The answer of K7M2-Q9XD:"),
            ImageBlock(media_type="image/png", data=b"\x89PNG picture"),
        ),
        schema={"type": "object", "properties": {"points": {"type": "number"}}},
        pseudonym="K7M2-Q9XD",
    )


def grader(
    claude: FakeClaude,
    choice: CliChoice | None = None,
    now: Callable[[], datetime] = lambda: NOW,
    report: Callable[[ConnectionReport], None] = lambda _report: None,
) -> ClaudeCodeBackend:
    chosen: CliChoice = choice or CliChoice(model="claude-opus-5-6", effort="high")
    cli = ClaudeCli(expected_version="2.1.346", run=claude)
    return ClaudeCodeBackend(cli, choice=lambda: chosen, report=report, now=now)


def test_grades_an_answer() -> None:
    claude = FakeClaude(events("grade_ok.jsonl"))

    reply: GradeReply = grader(claude).grade(request())

    recorded: Event = of_type(claude.events, "result")
    assert reply.output == recorded["structured_output"]
    assert reply.model == "claude-opus-5-5"  # the model that answered, as Claude Code says
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (2, 732)
    assert (reply.usage.cache_read_tokens, reply.usage.cache_write_tokens) == (0, 3278)
    assert reply.usage.cost_usd is None  # a subscription has no price per call
    assert reply.raw.count("\n") == len(claude.events)  # the whole output, for the record


def test_the_call() -> None:
    claude = FakeClaude(events("grade_ok.jsonl"))

    grader(claude).grade(request())

    ((args, stdin),) = claude.runs
    assert args[:6] == [
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
    ]
    assert json.loads(args[args.index("--json-schema") + 1]) == request().schema
    assert args[args.index("--system-prompt") + 1] == "You grade one answer."
    assert args[args.index("--tools") + 1] == ""  # no tools: it can't run anything
    for isolated in (
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--safe-mode",
    ):
        assert isolated in args
    assert args[args.index("--model") + 1] == "claude-opus-5-6"
    assert args[args.index("--effort") + 1] == "high"
    assert stdin.endswith("\n")
    assert stdin.count("\n") == 1  # one message
    message: Event = json.loads(stdin)
    assert message["type"] == "user"
    assert message["message"]["content"] == [
        {"type": "text", "text": "Exercise 1: declare a variable."},
        {"type": "text", "text": "The answer of K7M2-Q9XD:"},
        {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": "iVBORyBwaWN0dXJl"},
        },
    ]


def test_a_model_without_effort_levels() -> None:
    claude = FakeClaude(events("grade_ok.jsonl"))

    grader(claude, CliChoice(model="claude-haiku-4-5-20251001")).grade(request())

    ((args, _stdin),) = claude.runs
    assert "--effort" not in args


@pytest.mark.parametrize(
    ("recording", "says"),
    [
        ("not_logged_in.jsonl", "Not logged in"),
        ("token_invalid.jsonl", "OAuth access token is invalid"),
        ("model_not_found.jsonl", "claude-nonexistent-9"),
    ],
)
def test_no_answer_could_be_graded(recording: str, says: str) -> None:
    with pytest.raises(GraderUnavailableError, match=says):
        grader(FakeClaude(events(recording))).grade(request())


@pytest.mark.parametrize(
    ("version", "says"), [("2.1.400", "2.1.400 is installed"), (None, "doesn't run")]
)
def test_only_the_pinned_version(version: str | None, says: str) -> None:
    claude = FakeClaude(events("grade_ok.jsonl"), version=version)

    with pytest.raises(GraderUnavailableError, match=says):
        grader(claude).grade(request())
    assert claude.runs == []  # nothing was sent


def test_claude_that_does_not_start() -> None:
    claude = FakeClaude(events("grade_ok.jsonl"), starts=False)

    with pytest.raises(GraderUnavailableError, match="doesn't start"):
        grader(claude).grade(request())


# ---- The usage limit -------------------------------------------------------------------------


def with_limit(found: list[Event], **info: object) -> list[Event]:
    changed: list[Event] = json.loads(json.dumps(found))
    of_type(changed, "rate_limit_event")["rate_limit_info"].update(info)
    return changed


def refused(resets_at: int | None) -> list[Event]:
    """How a refused call starts: Claude Code reports the limit before anything else."""
    recorded: list[Event] = events("grade_ok.jsonl")
    limit: Event = json.loads(json.dumps(of_type(recorded, "rate_limit_event")))
    limit["rate_limit_info"].update(status="rejected", isUsingOverage=False)
    if resets_at is None:
        del limit["rate_limit_info"]["resetsAt"]
    else:
        limit["rate_limit_info"]["resetsAt"] = resets_at
    # Whatever follows (a wait, an error, a result) is never read.
    return [recorded[0], limit, *recorded[1:]]


def test_the_usage_limit_stops_the_call_and_pauses_until_the_reset() -> None:
    claude = FakeClaude(refused(resets_at=RESETS))

    with pytest.raises(UsageLimitError) as raised:
        grader(claude).grade(request())

    assert raised.value.resume_after == datetime.fromtimestamp(RESETS, tz=UTC)
    assert claude.read == 2  # stopped right after the report


def test_the_usage_limit_without_a_reset_time() -> None:
    with pytest.raises(UsageLimitError) as raised:
        grader(FakeClaude(refused(resets_at=None))).grade(request())

    assert raised.value.resume_after == NOW + timedelta(minutes=30)


def test_the_usage_limit_as_an_error() -> None:
    found: list[Event] = events("not_logged_in.jsonl")
    of_type(found, "assistant")["error"] = "rate_limit"

    with pytest.raises(UsageLimitError):
        grader(FakeClaude(found)).grade(request())


def test_paid_extra_usage_pauses_grading_after_the_call() -> None:
    claude = FakeClaude(with_limit(events("grade_ok.jsonl"), isUsingOverage=True))
    clock: list[datetime] = [NOW]
    backend: ClaudeCodeBackend = grader(claude, now=lambda: clock[0])

    reply: GradeReply = backend.grade(request())  # this one is graded (and paid)
    with pytest.raises(UsageLimitError) as raised:
        backend.grade(request())

    assert reply.output is not None
    assert raised.value.resume_after == datetime.fromtimestamp(RESETS, tz=UTC)
    assert len(claude.runs) == 1  # the second was never sent
    clock[0] = datetime.fromtimestamp(RESETS + 1, tz=UTC)
    backend.grade(request())  # after the reset it grades again
    assert len(claude.runs) == 2


def test_paid_extra_usage_when_the_teacher_allows_it() -> None:
    claude = FakeClaude(with_limit(events("grade_ok.jsonl"), isUsingOverage=True))
    choice = CliChoice(model="claude-opus-5-6", effort="high", allow_extra_usage=True)
    backend: ClaudeCodeBackend = grader(claude, choice)

    backend.grade(request())
    backend.grade(request())

    assert len(claude.runs) == 2


# ---- A failed call: tried once more, then graded by hand -----------------------------------


def test_another_tool() -> None:
    found: list[Event] = events("grade_ok.jsonl")
    bash: Event = json.loads(json.dumps(of_type(found, "assistant")))
    bash["message"]["content"] = [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {}}]
    found.insert(1, bash)

    with pytest.raises(GraderError, match="Bash") as raised:
        grader(FakeClaude(found)).grade(request())

    assert raised.value.raw is not None
    assert not isinstance(raised.value, GraderUnavailableError)


def test_no_structured_result() -> None:
    found: list[Event] = events("grade_ok.jsonl")
    del of_type(found, "result")["structured_output"]

    with pytest.raises(GraderError, match="no structured result"):
        grader(FakeClaude(found)).grade(request())


def test_an_error_of_the_server() -> None:
    found: list[Event] = events("token_invalid.jsonl")
    of_type(found, "assistant")["error"] = "server_error"
    of_type(found, "result")["result"] = "API Error: 500 Internal server error"

    with pytest.raises(GraderError, match="500") as raised:
        grader(FakeClaude(found)).grade(request())

    assert not isinstance(raised.value, GraderUnavailableError | UsageLimitError)
    assert raised.value.raw is not None


def test_no_result() -> None:
    claude = FakeClaude(events("grade_ok.jsonl")[:2], returncode=1, stderr="Segmentation fault")

    with pytest.raises(GraderError, match="Segmentation fault"):
        grader(claude).grade(request())


def test_no_answer_in_time() -> None:
    claude = FakeClaude(events("grade_ok.jsonl")[:2], returncode=-9, timed_out=True)

    with pytest.raises(GraderError, match="No answer within 300 s"):
        grader(claude).grade(request())


# --- What each call tells about the connection (Settings) ---------------------------------------

RECORDED_REPORT = ConnectionReport(
    checked_at=NOW,
    credential_expires_at=datetime(2027, 1, 15, 3, 7, 8, 222000, tzinfo=UTC),
    five_hour=UsageWindow(used=0.37, resets_at=datetime.fromtimestamp(RESETS, tz=UTC)),
    seven_day=UsageWindow(used=0.15, resets_at=datetime.fromtimestamp(1798891200, tz=UTC)),
)


def test_each_call_reports_the_login_expiry_and_the_usage_windows() -> None:
    reports: list[ConnectionReport] = []

    grader(FakeClaude(events("grade_ok.jsonl")), report=reports.append).grade(request())

    assert reports == [RECORDED_REPORT]


def test_a_failed_login_is_reported() -> None:
    reports: list[ConnectionReport] = []

    with pytest.raises(GraderUnavailableError):
        grader(FakeClaude(events("not_logged_in.jsonl")), report=reports.append).grade(request())

    assert reports == [
        ConnectionReport(checked_at=NOW, problem="Not logged in · Please run /login")
    ]


def test_a_call_that_told_nothing_reports_nothing() -> None:
    reports: list[ConnectionReport] = []

    with pytest.raises(GraderError, match="No answer"):
        grader(FakeClaude([], timed_out=True), report=reports.append).grade(request())

    assert reports == []


def test_storing_the_report_never_fails_a_grade(caplog: pytest.LogCaptureFixture) -> None:
    def broken(_report: ConnectionReport) -> None:
        raise RuntimeError("database is locked")

    reply: GradeReply = grader(FakeClaude(events("grade_ok.jsonl")), report=broken).grade(request())

    assert reply.output == of_type(events("grade_ok.jsonl"), "result")["structured_output"]
    assert "Couldn't store what Claude Code reported" in caplog.text


def check(claude: FakeClaude) -> ConnectionReport:
    cli = ClaudeCli(expected_version="2.1.346", run=claude)
    return check_connection(cli, CliChoice(model="claude-opus-5-6", effort="high"), now=NOW)


def test_the_check_is_one_tiny_call_with_the_grading_model() -> None:
    claude = FakeClaude(events("grade_ok.jsonl"))

    report: ConnectionReport = check(claude)

    assert report == RECORDED_REPORT
    [(args, stdin)] = claude.runs
    assert args[args.index("--model") + 1] == "claude-opus-5-6"
    assert args[args.index("--effort") + 1] == "low"  # a few dozen tokens, not a grading call
    assert "--json-schema" not in args
    assert all(option in args for option in ISOLATION)
    assert json.loads(stdin)["message"]["content"] == [{"type": "text", "text": "OK?"}]


@pytest.mark.parametrize(
    "recording", ["not_logged_in.jsonl", "token_invalid.jsonl", "model_not_found.jsonl"]
)
def test_the_check_reports_claude_codes_own_words(recording: str) -> None:
    report: ConnectionReport = check(FakeClaude(events(recording)))

    assert report.problem == of_type(events(recording), "result")["result"]


def test_the_check_with_a_full_usage_window_is_no_problem() -> None:
    found: list[Event] = events("grade_ok.jsonl")
    limit: Event = of_type(found, "rate_limit_event")
    limit["rate_limit_info"]["status"] = "rejected"
    limit["rate_limit_info"]["unifiedWindows"]["five_hour"]["utilization"] = 1.0

    report: ConnectionReport = check(FakeClaude(found))

    assert report.problem is None  # the login works; the window shows when grading goes on
    assert report.five_hour == UsageWindow(
        used=1.0, resets_at=datetime.fromtimestamp(RESETS, tz=UTC)
    )


def test_the_check_reports_a_server_error() -> None:
    found: list[Event] = events("grade_ok.jsonl")
    result: Event = of_type(found, "result")
    result.update(is_error=True, result="API Error: 529 Overloaded", structured_output=None)

    assert check(FakeClaude(found)).problem == "API Error: 529 Overloaded"


def test_the_check_without_an_answer() -> None:
    assert check(FakeClaude([], timed_out=True)).problem == "No answer within 60 s"


def test_the_check_with_the_wrong_version_calls_nothing() -> None:
    claude = FakeClaude(events("grade_ok.jsonl"), version="2.1.300")

    report: ConnectionReport = check(claude)

    assert report.problem == (
        "Claude Code 2.1.300 is installed, but TRACE was built and tested with 2.1.346"
    )
    assert claude.runs == []
