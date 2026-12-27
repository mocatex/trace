"""The grader TRACE uses, by the `grader_backend` setting."""

from collections.abc import Callable

from trace_app.config import GraderBackendName
from trace_app.llm.backend import GraderBackend
from trace_app.llm.claude_cli import ClaudeCli
from trace_app.llm.claude_code import ClaudeCodeBackend, CliChoice, CliReport
from trace_app.llm.fake import FakeBackend, FakeSettings


def make_grader(
    name: GraderBackendName,
    fake_settings: Callable[[], FakeSettings],
    claude_cli: ClaudeCli | None,
    cli_choice: Callable[[ClaudeCli], CliChoice],
    cli_report: Callable[[CliReport], None],
) -> GraderBackend | None:
    """None while that grader isn't available: Claude Code runs only in TRACE's container
    (`claude_cli` is None elsewhere), the API comes later. `fake_settings` and `cli_choice`
    are read at every answer (the Settings page); `cli_report` gets what each Claude Code call
    told about the connection."""
    match name:
        case "fake":
            return FakeBackend(fake_settings)
        case "cli":
            if claude_cli is None:
                return None
            cli: ClaudeCli = claude_cli
            return ClaudeCodeBackend(cli, choice=lambda: cli_choice(cli), report=cli_report)
        case "api":
            return None


def grader_available(name: GraderBackendName, claude_cli: ClaudeCli | None) -> bool:
    return name == "fake" or (name == "cli" and claude_cli is not None)
