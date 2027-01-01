"""Fixtures shared by all tests."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from trace_app.config import Settings
from trace_app.db.migrate import upgrade_database
from trace_app.dev_scans import Manifest, make_sets
from trace_app.main import create_app
from trace_app.storage.data_dir import DataDir


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings with a temporary data directory: tests never touch data-dev/ or real data.
    No worker thread: tests that need jobs run them themselves, step by step."""
    return Settings(
        grader_backend="fake",
        data_dir=tmp_path / "data",
        run_jobs=False,
        name_reader=False,
        extra_hosts="testserver",  # what TestClient calls itself
    )


@pytest.fixture(scope="session")
def empty_database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An empty database with every migration run. Tests start with a copy of it, as running
    them all takes most of a second. The migrations have tests of their own."""
    data_dir = DataDir(root=tmp_path_factory.mktemp(basename="empty-database"))
    upgrade_database(data_dir)
    return data_dir.database


@pytest.fixture
def client(settings: Settings, empty_database: Path) -> Iterator[TestClient]:
    """The running app (startup done) on a fresh temporary database."""
    database: Path = DataDir(root=settings.data_dir).database
    if not database.exists():  # otherwise the test has prepared its own
        database.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(empty_database, database)
    with TestClient(create_app(settings)) as client:
        yield client


class ScanSets:
    """The made-up scan sets (trace_app.dev_scans), each generated on first use."""

    def __init__(self, root: Path) -> None:
        self.root: Path = root
        self._manifests: dict[str, Manifest] = {}

    def __call__(self, name: str) -> tuple[Path, Manifest]:
        """The set's folder and its manifest (the truth about its pages)."""
        if name not in self._manifests:
            self._manifests |= make_sets(out_dir=self.root, only=[name])
        return self.root / name, self._manifests[name]


@pytest.fixture(scope="session")
def scan_sets(tmp_path_factory: pytest.TempPathFactory) -> ScanSets:
    return ScanSets(root=tmp_path_factory.mktemp(basename="scan-sets"))
