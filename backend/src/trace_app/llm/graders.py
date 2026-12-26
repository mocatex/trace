"""The grader TRACE uses, by the `grader_backend` setting."""

from trace_app.config import GraderBackendName
from trace_app.llm.backend import GraderBackend
from trace_app.llm.fake import FakeBackend, FakeSettings

FAKE_DELAY_SECONDS: float = 1.0
"""The fake grader takes this long per answer, so a run can be watched (its Settings card
comes with the run controls, M7 step 3)."""


def make_grader(name: GraderBackendName) -> GraderBackend | None:
    """None while that grader isn't built yet: Claude Code comes with M8, the API later."""
    if name != "fake":
        return None
    return FakeBackend(lambda: FakeSettings(delay_seconds=FAKE_DELAY_SECONDS))


def grader_available(name: GraderBackendName) -> bool:
    return name == "fake"
