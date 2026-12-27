import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from tests.helpers import write_lock_free
from trace_app.llm.backend import GraderUnavailableError
from trace_app.llm.claude_cli import ClaudeCli, OnLine, Ran
from trace_app.llm.claude_code import CliChoice, CliReport, UsageWindow
from trace_app.services import claude_code
from trace_app.services.claude_code import ClaudeCodeSettings, ModelSetting
from trace_app.storage.data_dir import DataDir

FIXTURES: Path = Path(__file__).parents[1] / "fixtures" / "claude_cli"


class Lister:
    """A Claude Code that lists the recorded models (or the given lines), and notes whether
    others could write to the database meanwhile."""

    def __init__(self, data_dir: DataDir, name: str = "models.jsonl") -> None:
        self.lines: list[str] = (FIXTURES / name).read_text().splitlines(keepends=True)
        self.data_dir: DataDir = data_dir
        self.lock_free: list[bool] = []

    def __call__(self, _args: Sequence[str], _stdin: str, _timeout: float, _on: OnLine) -> Ran:
        self.lock_free.append(write_lock_free(self.data_dir.database))
        return Ran(lines=self.lines, stderr="", returncode=0)

    def add_model(self, model: str, label: str) -> None:
        answer = json.loads(self.lines[0])
        answer["response"]["response"]["models"].insert(
            1,
            {
                "value": model,
                "resolvedModel": model,
                "displayName": label,
                "supportedEffortLevels": ["low", "medium", "high", "xhigh", "max"],
            },
        )
        self.lines = [json.dumps(answer) + "\n"]


def cli(lister: Lister) -> ClaudeCli:
    return ClaudeCli(expected_version="2.1.346", run=lister, models_cache_seconds=0)


def test_first_use_takes_the_newest_opus_and_sonnet(
    sessions: sessionmaker[Session], session: Session, data_dir: DataDir
) -> None:
    lister = Lister(data_dir)

    choice: CliChoice = claude_code.grading_choice(sessions, cli(lister))

    assert choice == CliChoice(model="claude-opus-5-6", effort="high", allow_extra_usage=False)
    assert claude_code.get_settings(session) == ClaudeCodeSettings(
        grading=ModelSetting(model="claude-opus-5-6", effort="high"),
        preparing=ModelSetting(model="claude-sonnet-5-6", effort="high"),
    )
    assert lister.lock_free == [True]  # listed outside any transaction


def test_the_choice_stays_when_a_newer_model_comes(
    sessions: sessionmaker[Session], data_dir: DataDir
) -> None:
    lister = Lister(data_dir)
    claude_code.grading_choice(sessions, cli(lister))
    lister.add_model("claude-opus-5-7", "Opus 5.7")

    choice: CliChoice = claude_code.grading_choice(sessions, cli(lister))

    assert choice.model == "claude-opus-5-6"
    assert len(lister.lock_free) == 1  # asked only the first time


def test_not_logged_in_chooses_nothing(
    sessions: sessionmaker[Session], session: Session, data_dir: DataDir
) -> None:
    lister = Lister(data_dir, "models_not_logged_in.jsonl")

    with pytest.raises(GraderUnavailableError, match="isn't logged in"):
        claude_code.grading_choice(sessions, cli(lister))

    assert claude_code.get_settings(session) is None  # Opus 5.5 would be a wrong "newest"


def test_with_a_token_the_built_in_list_is_used_and_noted(
    sessions: sessionmaker[Session], session: Session, data_dir: DataDir
) -> None:
    lister = Lister(data_dir, "models_not_logged_in.jsonl")
    answer = json.loads(lister.lines[0])
    answer["response"]["response"]["account"]["tokenSource"] = "CLAUDE_CODE_OAUTH_TOKEN"
    lister.lines = [json.dumps(answer) + "\n"]

    choice: CliChoice = claude_code.grading_choice(sessions, cli(lister))

    assert choice.model == "claude-opus-5-5"  # all a token can see; Opus 5.6 works as well
    assert claude_code.get_settings(session) == ClaudeCodeSettings(
        grading=ModelSetting(model="claude-opus-5-5", effort="high"),
        preparing=ModelSetting(model="claude-sonnet-5-5", effort="high"),
        listed_from="built_in",
    )


# --- What Claude Code last reported -----------------------------------------------------------

NOW: datetime = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
EXPIRES: datetime = datetime(2027, 1, 15, 3, 7, 8, 222000, tzinfo=UTC)  # in the recording


class Claude:
    """Claude Code of TRACE's image: lists the recorded models when asked for them and answers
    every other call with a recorded call."""

    def __init__(
        self,
        data_dir: DataDir,
        models: str = "models.jsonl",
        call: str = "grade_ok.jsonl",
        version: str = "2.1.346",
    ) -> None:
        self.models: list[str] = (FIXTURES / models).read_text().splitlines(keepends=True)
        self.call: list[str] = (FIXTURES / call).read_text().splitlines(keepends=True)
        self.version: str = version
        self.data_dir: DataDir = data_dir
        self.calls: list[list[str]] = []
        self.lock_free: list[bool] = []

    def __call__(self, args: Sequence[str], stdin: str, _timeout: float, on: OnLine) -> Ran:
        if list(args) == ["--version"]:
            return Ran(lines=[f"{self.version} (Claude Code)\n"], stderr="", returncode=0)
        if list(args[:2]) == ["auth", "status"]:
            return Ran(lines=['{"loggedIn": true}\n'], stderr="", returncode=0)
        self.lock_free.append(write_lock_free(self.data_dir.database))
        if "control_request" in stdin:
            return Ran(lines=self.models, stderr="", returncode=0)
        self.calls.append(list(args))
        for line in self.call:
            on(line)
        return Ran(lines=self.call, stderr="", returncode=0)


def test_the_check_chooses_the_models_first(
    sessions: sessionmaker[Session], session: Session, data_dir: DataDir
) -> None:
    claude = Claude(data_dir)

    report: CliReport = claude_code.check(
        sessions, ClaudeCli(expected_version="2.1.346", run=claude), now=NOW
    )

    assert report.problem is None
    assert report.credential_expires_at == EXPIRES
    assert claude_code.get_report(session) == report
    assert claude_code.get_settings(session) is not None
    [call] = claude.calls
    assert call[call.index("--model") + 1] == "claude-opus-5-6"
    assert claude.lock_free == [True, True]  # listing and the call: outside any transaction


def test_the_check_without_a_login(
    sessions: sessionmaker[Session], session: Session, data_dir: DataDir
) -> None:
    claude = Claude(data_dir, models="models_not_logged_in.jsonl")

    claude_code.check(sessions, ClaudeCli(expected_version="2.1.346", run=claude), now=NOW)

    report: CliReport | None = claude_code.get_report(session)
    assert report is not None
    assert report.problem == (
        "Claude Code isn't logged in, so it can't tell which models your account offers"
    )
    assert claude.calls == []


def test_the_check_with_the_wrong_version(
    sessions: sessionmaker[Session], data_dir: DataDir
) -> None:
    claude = Claude(data_dir, version="2.1.300")

    report: CliReport = claude_code.check(
        sessions, ClaudeCli(expected_version="2.1.346", run=claude), now=NOW
    )

    assert report.problem is not None
    assert "2.1.300 is installed" in report.problem
    assert claude.lock_free == []  # neither listed nor called


def test_a_report_is_stored_as_it_came(sessions: sessionmaker[Session], session: Session) -> None:
    report = CliReport(
        checked_at=NOW,
        credential_expires_at=EXPIRES,
        five_hour=UsageWindow(used=0.37, resets_at=NOW),
        seven_day=UsageWindow(used=1.02, resets_at=None),
        using_extra_usage=True,
    )

    claude_code.store_report(sessions, report)

    assert claude_code.get_report(session) == report


def test_a_call_stopped_before_its_end_keeps_the_known_expiry(
    sessions: sessionmaker[Session], session: Session
) -> None:
    claude_code.store_report(sessions, CliReport(checked_at=NOW, credential_expires_at=EXPIRES))
    later = CliReport(checked_at=NOW, five_hour=UsageWindow(used=1.0, resets_at=NOW))

    claude_code.store_report(sessions, later)

    stored: CliReport | None = claude_code.get_report(session)
    assert stored is not None
    assert stored.credential_expires_at == EXPIRES
    assert stored.five_hour == later.five_hour


def test_a_failed_call_replaces_the_last_report(
    sessions: sessionmaker[Session], session: Session
) -> None:
    claude_code.store_report(sessions, CliReport(checked_at=NOW, credential_expires_at=EXPIRES))
    failed = CliReport(checked_at=NOW, problem="Not logged in · Please run /login")

    claude_code.store_report(sessions, failed)

    assert claude_code.get_report(session) == failed
