"""The AI provider TRACE uses, by the `grader_backend` setting (TRACE_GRADER_BACKEND). There is no
choice in the UI yet; a new provider gets its line here."""

from trace_app.config import GraderBackendName
from trace_app.llm.claude_cli import ClaudeCli
from trace_app.llm.claude_code_provider import ClaudeCodeProvider
from trace_app.llm.claude_install import ClaudeInstall
from trace_app.llm.fake import FakeProvider
from trace_app.llm.provider import Provider


def make_provider(
    name: GraderBackendName,
    claude_cli: ClaudeCli | None,
    claude_install: ClaudeInstall | None = None,
) -> Provider | None:
    """None for the API, which comes later (M16). Claude Code exists only in TRACE's container
    (`claude_cli` is None elsewhere): its provider then isn't `available`."""
    match name:
        case "fake":
            return FakeProvider()
        case "cli":
            return ClaudeCodeProvider(claude_cli, install=claude_install)
        case "api":
            return None
