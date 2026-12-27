"""Which AI provider TRACE uses, by TRACE_GRADER_BACKEND."""

from trace_app.llm.claude_cli import ClaudeCli
from trace_app.llm.claude_code import ClaudeCodeBackend
from trace_app.llm.claude_code_provider import ClaudeCodeProvider
from trace_app.llm.fake import FakeBackend, FakeProvider
from trace_app.llm.provider import ConnectionReport, Provider, ProviderSettings
from trace_app.llm.providers import make_provider


def settings() -> ProviderSettings:
    return ProviderSettings()


def ignore(_report: ConnectionReport) -> None:
    pass


def test_claude_code_only_in_traces_container() -> None:
    in_image: Provider | None = make_provider("cli", ClaudeCli(expected_version="2.1.346"))

    assert isinstance(in_image, ClaudeCodeProvider)
    assert in_image.available
    assert in_image.login is not None
    assert isinstance(in_image.grader(settings, ignore), ClaudeCodeBackend)
    # Run natively, TRACE has no ClaudeCli and never runs the laptop's own Claude Code.
    natively: Provider | None = make_provider("cli", None)
    assert natively is not None
    assert not natively.available
    assert natively.login is None


def test_the_fake_grader_and_the_api() -> None:
    fake: Provider | None = make_provider("fake", None)

    assert isinstance(fake, FakeProvider)
    assert (fake.available, fake.login) == (True, None)
    assert isinstance(fake.grader(settings, ignore), FakeBackend)
    assert make_provider("api", ClaudeCli(expected_version="2.1.346")) is None  # M16
