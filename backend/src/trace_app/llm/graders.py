"""The grader TRACE uses, by the `grader_backend` setting."""

from collections.abc import Callable

from trace_app.config import GraderBackendName
from trace_app.llm.backend import GraderBackend
from trace_app.llm.fake import FakeBackend, FakeSettings


def make_grader(
    name: GraderBackendName, fake_settings: Callable[[], FakeSettings]
) -> GraderBackend | None:
    """None while that grader isn't built yet: Claude Code comes with M8, the API later.
    `fake_settings` is read at every answer (the Settings page's "Fake grader" card)."""
    return FakeBackend(fake_settings) if name == "fake" else None


def grader_available(name: GraderBackendName) -> bool:
    return name == "fake"
