"""Fixtures for the integration tests."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine

from trace_app.config import Settings
from trace_app.db.engine import create_db_engine
from trace_app.storage.data_dir import DataDir


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    """A second connection to the app's database, to look at what the API stored.

    It connects only when first used; tests that use it also use `client`, which has
    created the database by then.
    """
    engine: Engine = create_db_engine(path=DataDir(root=settings.data_dir).database)
    yield engine
    engine.dispose()
