"""Fixtures for the integration tests."""

import hashlib
from collections.abc import Callable, Iterator, Sequence

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from tests.conftest import ScanSets
from tests.helpers import sheets
from tests.integration.test_pseudonymization import Ready
from trace_app.config import Settings
from trace_app.db.engine import create_db_engine, create_session_factory
from trace_app.domain.regions import Rect
from trace_app.ingestion import page_images
from trace_app.ingestion.page_images import RenderedPage
from trace_app.jobs import render_scans
from trace_app.jobs.grade_answers import GradeAnswers
from trace_app.jobs.handler import JobContext
from trace_app.jobs.worker import JobWorker
from trace_app.llm.backend import GraderBackend
from trace_app.services import blanks
from trace_app.services.jobs import GRADE_JOB
from trace_app.storage.data_dir import DataDir


def _content(image: Image.Image) -> tuple[str, tuple[int, int], bytes]:
    return image.mode, image.size, hashlib.blake2b(image.tobytes()).digest()


@pytest.fixture(scope="package", autouse=True)
def _same_pages_once() -> Iterator[None]:
    """Many tests upload the same few scans. What only depends on a page's pixels is worked out
    once per page: its WebP files, and how much is written in an area. Both have unit tests,
    which run without this."""
    prepare = page_images.prepare
    written_ink = blanks.written_ink
    prepared: dict[object, RenderedPage] = {}
    measured: dict[object, float] = {}

    def prepare_once(image: Image.Image) -> RenderedPage:
        key: object = _content(image)
        if key not in prepared:
            prepared[key] = prepare(image)
        return prepared[key]

    def measure_once(
        page: Image.Image, area: Rect, masks: Sequence[Rect], margin: int, dpi: int
    ) -> float:
        key: object = (_content(page), area, tuple(masks), margin, dpi)
        if key not in measured:
            measured[key] = written_ink(page, area, masks, margin, dpi)
        return measured[key]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(page_images, "prepare", prepare_once)
        patch.setattr(blanks, "written_ink", measure_once)
        yield


@pytest.fixture
def engine(settings: Settings) -> Iterator[Engine]:
    """A second connection to the app's database, to look at what the API stored.

    It connects only when first used; tests that use it also use `client`, which has
    created the database by then.
    """
    engine: Engine = create_db_engine(path=DataDir(root=settings.data_dir).database)
    yield engine
    engine.dispose()


@pytest.fixture
def sessions(client: TestClient, engine: Engine) -> sessionmaker[Session]:
    """Sessions on the app's database (created by `client`)."""
    return create_session_factory(engine=engine)


@pytest.fixture
def session(sessions: sessionmaker[Session]) -> Iterator[Session]:
    """One session on the app's database, e.g. to look at what the API stored."""
    with sessions() as session:
        yield session


@pytest.fixture
def data_dir(settings: Settings) -> DataDir:
    return DataDir(root=settings.data_dir)


@pytest.fixture
def run_jobs(sessions: sessionmaker[Session], data_dir: DataDir) -> Callable[[], None]:
    """Runs every waiting scan job to its end, in this thread (as TRACE's worker would)."""
    worker = JobWorker(
        context=JobContext(session_factory=sessions, data_dir=data_dir),
        handlers={render_scans.TYPE: render_scans.RenderScans()},
    )

    def run() -> None:
        while worker.run_next():
            pass

    return run


@pytest.fixture
def exam(client: TestClient, scan_sets: ScanSets, run_jobs: Callable[[], None]) -> Ready:
    """Confirmed: 3 copies, 2 exercises each; the first answer blank by the teacher's choice, the
    others not, so 5 answers go to the AI."""
    ready = Ready(client, scan_sets, run_jobs)
    ready.make_ready()
    for number, sheet in enumerate(s for copy in ready.copies for s in sheets(client, copy)):
        url: str = f"/api/answer-sheets/{sheet['id']}/blank"
        assert client.put(url=url, json={"blank": number == 0}).status_code == 200
    assert ready.confirm().status_code == 200
    return ready


@pytest.fixture
def grade_with(
    sessions: sessionmaker[Session], data_dir: DataDir
) -> Callable[[GraderBackend], None]:
    """Runs every waiting grading run to its end (or pause), in this thread."""

    def run(grader: GraderBackend) -> None:
        worker = JobWorker(
            context=JobContext(session_factory=sessions, data_dir=data_dir, grader=grader),
            handlers={GRADE_JOB: GradeAnswers()},
        )
        while worker.run_next():
            pass

    return run
