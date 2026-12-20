import pytest
from pydantic import ValidationError

from trace_app.config import Settings


def test_fake_backend_is_the_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(name="TRACE_GRADER_BACKEND", raising=False)
    # should now fallback to default: "fake"

    assert Settings().grader_backend == "fake"


def test_backend_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name="TRACE_GRADER_BACKEND", value="cli")

    assert Settings().grader_backend == "cli"


def test_unknown_backend_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name="TRACE_GRADER_BACKEND", value="gpt")

    with pytest.raises(expected_exception=ValidationError):
        Settings()
