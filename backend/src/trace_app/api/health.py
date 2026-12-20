"""GET /api/health: is the backend running, and how is it configured?"""

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from trace_app import __version__
from trace_app.api.deps import SettingsDep
from trace_app.config import GraderBackendName

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    grader_backend: GraderBackendName


@router.get(path="/health")
def get_health(settings: SettingsDep) -> Health:
    return Health(status="ok", version=__version__, grader_backend=settings.grader_backend)
