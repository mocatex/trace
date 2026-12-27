"""Dependencies that routes declare as parameters (FastAPI dependency injection)."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session, sessionmaker

from trace_app.config import Settings
from trace_app.llm.provider import Provider
from trace_app.services.self_test import SelfTests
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


def get_provider(request: Request) -> Provider | None:
    """The AI provider TRACE grades with (`TRACE_GRADER_BACKEND`); None for one that doesn't
    exist yet (the API, M16)."""
    return request.app.state.ai_provider  # ty: ignore[unsound-return]


ProviderDep = Annotated[Provider | None, Depends(get_provider)]


def get_self_tests(request: Request) -> SelfTests:
    """The self-test from Settings > AI: one at a time in TRACE."""
    self_tests = request.app.state.self_tests
    assert isinstance(self_tests, SelfTests)
    return self_tests


SelfTestsDep = Annotated[SelfTests, Depends(get_self_tests)]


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
