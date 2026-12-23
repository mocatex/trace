"""/api/dev: developer helpers, only there with dev tools on (config.py)."""

from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.jobs import JobOut
from trace_app.jobs import demo
from trace_app.services import jobs

router = APIRouter(prefix="/dev", tags=["dev"], responses=ERROR_RESPONSES)


class DemoJobIn(BaseModel):
    count: int = Field(default=30, ge=1, le=1000)
    seconds: float = Field(default=1.0, ge=0, le=60)
    """How long each item takes."""
    start_at: datetime | None = None
    """Later: waits as `scheduled` until then."""
    end_at: datetime | None = None
    """Pauses by itself at this time."""


@router.post(path="/demo-job", status_code=status.HTTP_201_CREATED)
def start_demo_job(body: DemoJobIn, session: SessionDep) -> JobOut:
    """A job that only counts, slowly: to try pausing, resuming and cancelling."""
    job = jobs.create_job(
        session,
        type=demo.TYPE,
        payload=demo.payload(count=body.count, seconds=body.seconds),
        start_at=body.start_at,
        end_at=body.end_at,
    )
    session.commit()
    return JobOut.model_validate(obj=job)
