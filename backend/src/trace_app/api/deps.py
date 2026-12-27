"""Dependencies that routes declare as parameters (FastAPI dependency injection)."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from trace_app.config import Settings
from trace_app.llm.claude_cli import ClaudeCli
from trace_app.storage.data_dir import DataDir


def get_settings(request: Request) -> Settings:
    """The settings the app was created with (see `main.create_app`)."""
    settings = request.app.state.settings  # app.state is untyped -> check what we get
    assert isinstance(settings, Settings)
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_data_dir(request: Request) -> DataDir:
    """The data directory the app was started with."""
    data_dir = request.app.state.data_dir
    assert isinstance(data_dir, DataDir)
    return data_dir


DataDirDep = Annotated[DataDir, Depends(get_data_dir)]


def get_claude_cli(request: Request) -> ClaudeCli | None:
    """The Claude Code CLI of the Docker image, or None when TRACE runs natively."""
    claude_cli = request.app.state.claude_cli
    assert isinstance(claude_cli, ClaudeCli | None)
    return claude_cli


ClaudeCliDep = Annotated[ClaudeCli | None, Depends(get_claude_cli)]


def get_session(request: Request) -> Iterator[Session]:
    """A database session for one request. Services commit; anything not committed is
    rolled back when the request ends."""
    session_factory = request.app.state.session_factory
    assert isinstance(session_factory, sessionmaker)
    with session_factory() as session:
        assert isinstance(session, Session)
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def get_sessions(request: Request) -> sessionmaker[Session]:
    """For a route that does slow work (an AI call) between short sessions of its own, so no
    transaction stays open while it waits (build plan §3.5)."""
    session_factory = request.app.state.session_factory
    assert isinstance(session_factory, sessionmaker)
    return session_factory  # ty: ignore[unsound-return]  # main.create_app stores a sessionmaker[Session]


SessionsDep = Annotated[sessionmaker[Session], Depends(get_sessions)]
