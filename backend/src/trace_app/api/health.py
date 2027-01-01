"""GET /api/health: is the backend running, and how is it configured?"""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.orm import Session

from trace_app import __version__
from trace_app.api.deps import ProviderDep, SessionDep, SettingsDep
from trace_app.config import GraderBackendName
from trace_app.db.engine import end_transaction
from trace_app.llm.provider import (
    Connection,
    Credentials,
    Provider,
    ProviderId,
    ProviderIssue,
    ProviderSettings,
)
from trace_app.services import ai
from trace_app.storage import data_folder
from trace_app.storage.data_dir import DataDir
from trace_app.storage.data_folder import DataFolder

router = APIRouter(tags=["health"])


class AiHealth(BaseModel):
    """The AI provider in a few words, for the sidebar; details in Settings."""

    provider: ProviderId
    version: str | None
    credentials: Credentials
    issue: ProviderIssue | None
    """What to fix, if anything."""


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    grader_backend: GraderBackendName
    ai: AiHealth | None
    """None for a provider TRACE doesn't have yet (the API, M16)."""
    dev_tools: bool
    """Developer helpers are on (`/api/dev/...`), e.g. the demo job on the Settings page."""
    data_folder: DataFolder | None
    """Where TRACE's data is on this computer; the page can open it with trace:// links. None
    if that isn't set up (launcher/setup-link)."""


@router.get(path="/health")
def get_health(settings: SettingsDep, provider: ProviderDep, session: SessionDep) -> Health:
    return Health(
        status="ok",
        version=__version__,
        grader_backend=settings.grader_backend,
        ai=_ai(session, provider) if provider is not None else None,
        dev_tools=settings.dev_tools_on,
        data_folder=data_folder.find(DataDir(root=settings.data_dir)),
    )


def _ai(session: Session, provider: Provider) -> AiHealth:
    chosen: ProviderSettings = ai.get_settings(session, provider.id)
    end_transaction(session)  # asking Claude Code can take seconds
    connection: Connection = provider.connection(chosen)
    return AiHealth(
        provider=provider.id,
        version=connection.version,
        credentials=connection.credentials,
        issue=ai.issue(connection, ai.get_report(session, provider.id), now=datetime.now(tz=UTC)),
    )
