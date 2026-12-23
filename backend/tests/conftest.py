"""Fixtures shared by all tests."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from trace_app.config import Settings
from trace_app.main import create_app


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with a temporary data directory: tests never touch data-dev/ or real data.
    No worker thread: tests that need jobs run them themselves, step by step."""
    return Settings(grader_backend="fake", data_dir=tmp_path / "data", run_jobs=False)


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    """The running app (startup done: lock, migrations) on a fresh temporary database."""
    with TestClient(create_app(settings)) as client:
        yield client
