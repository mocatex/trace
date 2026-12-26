"""/api/jobs: background work (rendering scans, grading) and its progress."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.domain.jobs import JobStatus, PauseReason
from trace_app.services import jobs

router = APIRouter(prefix="/jobs", tags=["jobs"], responses=ERROR_RESPONSES)


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    exam_id: int | None
    status: JobStatus
    done: int
    total: int | None
    """Known once the job has started."""
    start_at: datetime | None
    """Waits as `scheduled` until then."""
    end_at: datetime | None
    """Pauses by itself at this time."""
    pause_reason: PauseReason | None
    resume_after: datetime | None
    """After a usage limit: continues by itself at this time."""
    error: str | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


@router.get(path="")
def list_jobs(
    session: SessionDep, exam_id: int | None = None, active: bool = False
) -> list[JobOut]:
    """Newest first. `active`: only those not finished yet."""
    return [
        JobOut.model_validate(obj=j)
        for j in jobs.list_jobs(session, exam_id=exam_id, active=active)
    ]


@router.get(path="/{job_id}")
def get_job(job_id: int, session: SessionDep) -> JobOut:
    """Polled every second while its progress is shown."""
    return JobOut.model_validate(obj=jobs.get_job(session, job_id))


@router.post(path="/{job_id}/pause")
def pause_job(job_id: int, session: SessionDep) -> JobOut:
    """Running: finishes the items it started, then pauses (`pausing` until then). Queued:
    pauses at once. 409 `job_not_pausable` otherwise; `job_changed` if it just changed."""
    return JobOut.model_validate(obj=jobs.pause_job(session, job_id))


@router.post(path="/{job_id}/resume")
def resume_job(job_id: int, session: SessionDep) -> JobOut:
    """Paused: continues with what isn't done yet, until it's done (an end time no longer
    applies). 409 `job_not_resumable` otherwise."""
    return JobOut.model_validate(obj=jobs.resume_job(session, job_id))


class ScheduleIn(BaseModel):
    start_at: datetime | None = None
    """None: now."""
    end_at: datetime | None = None
    """None: runs until it's done."""


@router.post(path="/{job_id}/schedule")
def schedule_job(job_id: int, body: ScheduleIn, session: SessionDep) -> JobOut:
    """Waiting or paused: a new start and end time (e.g. the next night). 409
    `job_not_schedulable` otherwise, `job_end_before_start` for an end time that isn't after
    the start and in the future."""
    return JobOut.model_validate(
        obj=jobs.schedule_job(session, job_id, start_at=body.start_at, end_at=body.end_at)
    )


@router.post(path="/{job_id}/cancel")
def cancel_job(job_id: int, session: SessionDep) -> JobOut:
    """Ends the job for good; running items finish first (`cancelling` until then). What it
    has done stays. 409 `job_finished` if it already ended."""
    return JobOut.model_validate(obj=jobs.cancel_job(session, job_id))
