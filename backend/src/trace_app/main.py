"""Builds the FastAPI app
Start it with: uvicorn trace_app.main:create_app --factory
"""

import logging

from fastapi import FastAPI

from trace_app import __version__
from trace_app.api import health
from trace_app.config import Settings

logger: logging.Logger = logging.getLogger(name=__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create the app. Tests pass their own settings; otherwise they come from the environment."""
    settings: Settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    app = FastAPI(
        title="TRACE",
        version=__version__,
        # All backend routes live under /api; every other path belongs to the frontend.
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,  # no login -> no OAuth2 needed for docs
    )
    app.state.settings = settings
    app.include_router(health.router, prefix="/api")

    logger.info("TRACE %s started (grader backend: %s)", __version__, settings.grader_backend)
    return app
