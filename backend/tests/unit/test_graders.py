from trace_app.llm.claude_cli import ClaudeCli
from trace_app.llm.claude_code import ClaudeCodeBackend, CliChoice, CliReport
from trace_app.llm.fake import FakeBackend, FakeSettings
from trace_app.llm.graders import grader_available, make_grader


def choice(_cli: ClaudeCli) -> CliChoice:
    return CliChoice(model="claude-opus-5-6")


def ignore(_report: CliReport) -> None:
    pass


def test_claude_code_only_in_traces_container() -> None:
    in_image = ClaudeCli(expected_version="2.1.346")

    assert isinstance(make_grader("cli", FakeSettings, in_image, choice, ignore), ClaudeCodeBackend)
    assert grader_available("cli", in_image)
    # Run natively, TRACE has no ClaudeCli and never runs the laptop's own Claude Code.
    assert make_grader("cli", FakeSettings, None, choice, ignore) is None
    assert not grader_available("cli", None)


def test_the_fake_grader_and_the_api() -> None:
    assert isinstance(make_grader("fake", FakeSettings, None, choice, ignore), FakeBackend)
    assert grader_available("fake", None)
    assert make_grader("api", FakeSettings, None, choice, ignore) is None  # M16
    assert not grader_available("api", ClaudeCli(expected_version="2.1.346"))
