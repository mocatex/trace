"""Dependencies that routes declare as parameters (FastAPI dependency injection)."""

from typing import Annotated

from fastapi import Depends, Request

from trace_app.config import Settings


def get_settings(request: Request) -> Settings:
    """The settings the app was created with (see `main.create_app`)."""
    settings = request.app.state.settings  # app.state is untyped -> check what we get
    assert isinstance(settings, Settings)
    return settings


SettingsDep = Annotated[Settings, Depends(get_settings)]
