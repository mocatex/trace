"""Fixtures shared by all tests."""

from pathlib import Path

import pytest

from trace_app.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with a temporary data directory: tests never touch data-dev/ or real data."""
    return Settings(grader_backend="fake", data_dir=tmp_path / "data")
