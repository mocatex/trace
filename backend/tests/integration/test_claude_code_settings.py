import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from tests.helpers import write_lock_free
from trace_app.llm.backend import GraderUnavailableError
from trace_app.llm.claude_cli import ClaudeCli, OnLine, Ran
from trace_app.llm.claude_code import CliChoice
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
