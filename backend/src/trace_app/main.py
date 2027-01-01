"""Builds the FastAPI app
Start it with: uvicorn trace_app.main:create_app --factory
"""

import logging
import signal
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.engine.base import Engine
from sqlalchemy.orm import Session, sessionmaker

from trace_app import __version__
from trace_app.api import ai as ai_routes  # "ai" is the service here
from trace_app.api import (
    answer_sheets,
    calibration,
    classes,
    courses,
    dev,
    evaluation,
    exam_imports,
    exams,
    exercises,
    figures,
    final,
    gradebook,
    grading,
    health,
    jobs,
    late_exams,
    markdown,
    marks,
    matching,
    modules,
    observations,
    pseudonymization,
    regions,
    reports,
    review,
    scans,
    students,
    trash,
    vetoes,
)
from trace_app.api import settings as settings_api  # "settings" is the app's Settings here
from trace_app.api import updates as updates_routes
from trace_app.api.errors import register_error_handlers
from trace_app.api.own_requests import OwnRequestsOnly
from trace_app.config import Settings
from trace_app.db.engine import create_db_engine, create_session_factory
from trace_app.db.migrate import upgrade_database
from trace_app.frontend import serve_frontend
from trace_app.jobs.handler import JobContext
from trace_app.jobs.registry import HANDLERS
from trace_app.jobs.worker import JobWorker
from trace_app.llm.backend import GraderBackend
from trace_app.llm.claude_cli import ClaudeCli, end_running_claude
from trace_app.llm.claude_install import ClaudeInstall
from trace_app.llm.provider import Provider, Task
from trace_app.llm.providers import make_provider
from trace_app.services import ai, updates
from trace_app.services.exam_import import remove_unused_files as remove_unused_import_files
from trace_app.services.figures import remove_unused_files as remove_unused_figure_files
from trace_app.services.scans import name_stored_scans
from trace_app.services.scans import remove_unused_files as remove_unused_scan_files
from trace_app.services.self_test import SelfTests
from trace_app.start_errors import ShortStartErrors
from trace_app.storage.data_dir import DataDir
from trace_app.storage.layout import tidy
from trace_app.storage.lock import DataDirLock

logger: logging.Logger = logging.getLogger(name=__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the app. Tests pass their own settings; otherwise they come from the environment.

    Creating the app touches no files; the data directory is opened at startup (`lifespan`).
    """
    settings: Settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # Alembic's routine lines at every start; trace_app.db.migrate logs what matters.
    logging.getLogger(name="alembic.runtime.migration").setLevel(level=logging.WARNING)
    data_dir = DataDir(root=settings.data_dir)
    lock = DataDirLock(path=data_dir.lock_file, on_lost=lambda: _stop_trace())
    # Connects only when first used; writes only while the data directory is ours.
    engine: Engine = create_db_engine(path=data_dir.database, check=lock.check)
    session_factory: sessionmaker[Session] = create_session_factory(engine=engine)
    reading: Engine = create_db_engine(path=data_dir.database, check=lock.check, read_only=True)
    claude_cli, claude_install = _claude_code(settings)
    provider: Provider | None = make_provider(settings.grader_backend, claude_cli, claude_install)
    update_checker = updates.UpdateChecker(session_factory, settings.updates_url)
    worker = JobWorker(
        context=JobContext(
            session_factory=session_factory,
            data_dir=data_dir,
            read_names=settings.name_reader,
            grader=_grader(provider, session_factory),
            preparer=_grader(provider, session_factory, task="preparing"),
        ),
        handlers=HANDLERS,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        """Runs once at startup (before `yield`) and once at shutdown (after it)."""
        data_dir.root.mkdir(parents=True, exist_ok=True)
        lock.acquire()  # another TRACE uses this data directory: DataDirInUseError, no start
        try:
            tidy(data_dir)
            updates.forget_request(data_dir)
            revision: str | None = upgrade_database(data_dir=data_dir)
            with session_factory() as session:
                updates.remember_version(session)
                name_stored_scans(session, data_dir)
                removed: int = remove_unused_figure_files(session, data_dir)
                leftovers: int = remove_unused_scan_files(session, data_dir)
                imports: int = remove_unused_import_files(session, data_dir)
            if removed:
                logger.info("Removed %d figure pictures no exercise uses any more", removed)
            if leftovers:
                logger.info("Removed %d scan files of deleted uploads", leftovers)
            if imports:
                logger.info("Removed the files of %d deleted imports", imports)
            if claude_install is not None:
                claude_install.start()
            update_checker.start()
            if settings.run_jobs:
                worker.start()  # first resumes the jobs the last stop interrupted
            logger.info(
                "TRACE %s started (data: %s, database revision %s, grader backend: %s)",
                __version__,
                data_dir.root,
                revision,
                settings.grader_backend,
            )
            yield
        finally:
            if claude_install is not None:
                claude_install.stop()
            update_checker.stop()
            worker.stop()  # running items get a few seconds; the rest runs again next time
            lock.release()  # what still runs can't store anything from here on
            engine.dispose()
            reading.dispose()
            end_running_claude()  # its answers would be lost, and TRACE would wait for them

    app = FastAPI(
        title="TRACE",
        version=__version__,
        lifespan=lifespan,
        # All backend routes live under /api; every other path belongs to the frontend.
        # Only for development: the docs page loads its code from the internet.
        openapi_url="/api/openapi.json" if settings.dev_tools_on else None,
        docs_url="/api/docs",
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,  # no login -> no OAuth2 needed for docs
    )
    app.add_middleware(OwnRequestsOnly, hosts=settings.extra_hosts.replace(",", " ").split())
    app.add_middleware(ShortStartErrors)
    app.state.settings = settings
    app.state.data_dir = data_dir
    app.state.session_factory = session_factory
    app.state.reading_sessions = create_session_factory(engine=reading)
    app.state.ai_provider = provider
    app.state.self_tests = SelfTests()
    register_error_handlers(app)
    app.include_router(health.router, prefix="/api")
    app.include_router(classes.router, prefix="/api")
    app.include_router(students.router, prefix="/api")
    app.include_router(modules.router, prefix="/api")
    app.include_router(courses.router, prefix="/api")
    app.include_router(exams.router, prefix="/api")
    app.include_router(exercises.router, prefix="/api")
    app.include_router(exam_imports.router, prefix="/api")
    app.include_router(figures.router, prefix="/api")
    app.include_router(marks.router, prefix="/api")
    app.include_router(markdown.router, prefix="/api")
    app.include_router(settings_api.router, prefix="/api")
    app.include_router(ai_routes.router, prefix="/api")
    app.include_router(jobs.router, prefix="/api")
    app.include_router(scans.router, prefix="/api")
    app.include_router(regions.router, prefix="/api")
    app.include_router(answer_sheets.router, prefix="/api")
    app.include_router(late_exams.router, prefix="/api")
    app.include_router(matching.router, prefix="/api")
    app.include_router(pseudonymization.router, prefix="/api")
    app.include_router(grading.router, prefix="/api")
    app.include_router(calibration.router, prefix="/api")
    app.include_router(evaluation.router, prefix="/api")
    app.include_router(review.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    app.include_router(vetoes.router, prefix="/api")
    app.include_router(final.router, prefix="/api")
    app.include_router(gradebook.router, prefix="/api")
    app.include_router(observations.router, prefix="/api")
    app.include_router(trash.router, prefix="/api")
    app.include_router(updates_routes.router, prefix="/api")
    if settings.dev_tools_on:
        app.include_router(dev.router, prefix="/api")
    if settings.frontend_dir is not None:
        serve_frontend(app=app, directory=settings.frontend_dir)  # last: catches all other paths

    return app


def _stop_trace() -> None:
    """As `docker compose stop` does: uvicorn shuts down in an orderly way."""
    signal.raise_signal(signal.SIGTERM)


def _claude_code(settings: Settings) -> tuple[ClaudeCli | None, ClaudeInstall | None]:
    """Claude Code and its download. It exists only in TRACE's image, which sets the version it
    pins and where to install it."""
    if settings.claude_version is None:
        return None, None
    cli = ClaudeCli(expected_version=settings.claude_version)
    if settings.claude_dir is None:
        return cli, None
    return cli, ClaudeInstall(settings.claude_version, settings.claude_dir, cli.forget)


def _grader(
    provider: Provider | None, sessions: sessionmaker[Session], task: Task = "grading"
) -> GraderBackend | None:
    """The provider with the model chosen for `task`: it reads the chosen models at every call
    (picking them on first use) and stores what each call reports. None while the provider
    can't run here."""
    if provider is None or not provider.available:
        return None
    found: Provider = provider
    return found.grader(
        settings=lambda: ai.settings_for_use(sessions, found),
        report=lambda report: ai.store_report(sessions, found.id, report),
        task=task,
    )
