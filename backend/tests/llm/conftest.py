"""For the contract test (test_cli_contract.py): the real Claude Code in TRACE's container,
started by scripts/contract-test.sh. Ordinary pytest runs leave these tests out (marker `llm`)."""

import os
from pathlib import Path

import pytest

from tests.llm.contract import NOTES, Capture
from trace_app.llm.claude_cli import TOKEN, ClaudeCli, ClaudeCliStatus
from trace_app.llm.claude_code_provider import ClaudeCodeProvider
from trace_app.llm.provider import ModelChoice, ModelList


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if NOTES:
        terminalreporter.section(title="What Claude Code did")
        for note in NOTES:
            terminalreporter.write_line(line=note)


@pytest.fixture(scope="session")
def pinned() -> str:
    """The version pinned in TRACE's image. Elsewhere (e.g. on the Mac) the test would run the
    computer's own Claude Code with its own login, so it stops."""
    version: str | None = os.environ.get("TRACE_CLAUDE_VERSION")
    if version is None or not version.strip():
        pytest.exit(
            reason="The contract test runs only in TRACE's container: ./scripts/contract-test.sh",
            returncode=2,
        )
    return version


@pytest.fixture(scope="session")
def capture() -> Capture:
    return Capture()


@pytest.fixture(scope="session")
def cli(pinned: str, capture: Capture) -> ClaudeCli:
    """Claude Code with TRACE's own login (the claude-config volume, or the token from .env)."""
    cli = ClaudeCli(expected_version=pinned, run=capture)
    status: ClaudeCliStatus = cli.status()
    if not status.logged_in:
        pytest.exit(
            reason=(
                "Claude Code isn't logged in: log in from Settings > AI (or put a token into "
                ".env), then run the contract test again"
            ),
            returncode=2,
        )
    expires: str = (
        f", login expires {status.login_expires_at:%d.%m.%Y}"
        if status.login_expires_at is not None
        else ""
    )
    NOTES.append(f"Claude Code {status.version}, logged in with: {status.credentials}{expires}")
    return cli


@pytest.fixture(scope="session")
def listing(cli: ClaudeCli) -> ModelList:
    return cli.models()


@pytest.fixture(scope="session")
def grading_choice(listing: ModelList) -> ModelChoice:
    """What TRACE picks for grading on a new install (the newest Opus, effort high), or the
    model in TRACE_CONTRACT_MODEL."""
    choice: ModelChoice = ClaudeCodeProvider(cli=None).default_choice(listing, "grading")
    wanted: str | None = os.environ.get("TRACE_CONTRACT_MODEL")
    if wanted is not None and wanted.strip():
        efforts: tuple[str, ...] = next(
            (option.efforts for option in listing.models if option.id == wanted), ()
        )
        choice = ModelChoice(
            model=wanted, effort=choice.effort if choice.effort in efforts else None
        )
    NOTES.append(f"Paid calls with {choice.model}, effort {choice.effort or '-'}")
    return choice


@pytest.fixture
def no_login(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty config folder of its own and no token: Claude Code as on a fresh install. The
    real login (the claude-config volume) is never touched."""
    config: Path = tmp_path / "claude-config"
    config.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    monkeypatch.delenv(TOKEN, raising=False)
    return config


@pytest.fixture(scope="session")
def output_dir() -> Path:
    """Where the real output of each call is kept (data-dev/contract-test on the Mac, which
    git ignores), to look at and, when a recording is out of date, to copy by hand."""
    folder: Path = Path(os.environ.get("TRACE_DATA_DIR", "/tmp")) / "contract-test"
    folder.mkdir(parents=True, exist_ok=True)
    return folder
