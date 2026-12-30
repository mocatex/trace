"""/api/updates: TRACE's version, what's new, and newer versions (Settings > General and the
sidebar)."""

from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from trace_app import __version__
from trace_app.api.deps import DataDirDep, SessionDep, SessionsDep, SettingsDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.config import Settings
from trace_app.domain import markdown
from trace_app.domain.releases import Notes
from trace_app.services import updates
from trace_app.services.errors import ConflictError
from trace_app.storage import data_folder
from trace_app.storage.data_dir import DataDir
from trace_app.storage.data_folder import DataFolder

router = APIRouter(prefix="/updates", tags=["updates"], responses=ERROR_RESPONSES)


class NotesOut(BaseModel):
    version: str
    html: str


class UpdatesOut(BaseModel):
    version: str
    can_check: bool
    """Only a released TRACE looks for newer ones, not one built from the code."""
    enabled: bool
    checked_at: datetime | None
    check_failed: bool
    newer: list[NotesOut]
    """The versions after this one, the newest first."""
    news: list[NotesOut]
    """What's new since the version this TRACE was updated from, the newest first."""
    can_update: bool
    """The computer can answer the trace://update link."""


class UpdatesIn(BaseModel):
    enabled: bool


@router.get(path="")
def get_updates(session: SessionDep, settings: SettingsDep, data_dir: DataDirDep) -> UpdatesOut:
    return _out(session, settings, data_dir)


@router.put(path="")
def set_updates(
    body: UpdatesIn, session: SessionDep, settings: SettingsDep, data_dir: DataDirDep
) -> UpdatesOut:
    """Whether TRACE asks once a day for newer versions."""
    updates.set_enabled(session, body.enabled)
    return _out(session, settings, data_dir)


@router.post(path="/check")
def check_for_updates(
    sessions: SessionsDep, settings: SettingsDep, data_dir: DataDirDep
) -> UpdatesOut:
    """Asks now, whether or not the daily check is on."""
    if settings.updates_url is None:
        raise ConflictError(
            code="updates_off", message="Only a released TRACE can look for new versions"
        )
    updates.check(sessions, settings.updates_url)
    with sessions() as session:
        return _out(session, settings, data_dir)


@router.post(path="/request", status_code=status.HTTP_204_NO_CONTENT)
def request_update(session: SessionDep, data_dir: DataDirDep) -> None:
    """Right before the page opens the trace://update link."""
    updates.request_update(session, data_dir)


def _out(session: Session, settings: Settings, data_dir: DataDir) -> UpdatesOut:
    found: updates.Found | None = updates.last_check(session)
    folder: DataFolder | None = data_folder.find(data_dir)
    return UpdatesOut(
        version=__version__,
        can_check=settings.updates_url is not None,
        enabled=updates.is_enabled(session),
        checked_at=found.checked_at if found is not None else None,
        check_failed=found is not None and found.failed,
        newer=_notes(updates.newer_versions(session)) if settings.updates_url is not None else [],
        news=_notes(updates.news(session, settings.changelog)),
        can_update=folder is not None and folder.can_update,
    )


def _notes(found: list[Notes]) -> list[NotesOut]:
    return [
        NotesOut(version=str(notes.version), html=markdown.to_html(notes.text, figures={}))
        for notes in found
    ]
