"""Jobs as the teacher sees them: start, look at, pause, resume, schedule, cancel (build plan
§3.7).

The worker (`jobs/worker.py`) runs them. Both only talk through the job's row: a pause here
sets `pausing`, and the worker sees it before its next item. Every status change is a
compare-and-set (`UPDATE … WHERE status = <the status read>`), so a change by the worker in
between is never overwritten.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Any, Final

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.job import Job
from trace_app.db.queries import rows_changed
from trace_app.domain.jobs import CANCELLABLE, FINISHED, JobStatus, PauseReason
from trace_app.domain.json import JSONObject
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError

GRADE_JOB: Final[str] = "grade"
"""A grading run (services/grading.py): payload {}."""
REGRADE_JOB: Final[str] = "regrade"
"""Grades one answer again (services/teacher_notes.py): payload {"sheet_id"}."""
REGRADE_EXERCISE_JOB: Final[str] = "regrade_exercise"
"""Grades an exercise again from the review, all of it or some answers
(services/exercise_regrades.py): payload {"exercise_id", "sheet_ids"}."""


def create_job(
    session: Session,
    type: str,
    payload: JSONObject,
    exam_id: int | None = None,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> Job:
    """A new job, queued (or scheduled, with a `start_at` in the future). Added to the session
    only: the caller commits it together with whatever the job is for (e.g. the upload)."""
    job = Job(
        type=type,
        payload=payload,
        exam_id=exam_id,
        status=_waiting_status(start_at, end_at).value,
        start_at=start_at,
        end_at=end_at,
    )
    session.add(instance=job)
    session.flush()  # so the audit event links to the exam
    audit.record(
        session,
        entity=job,
        action="created",
        payload={
            "type": type,
            "start_at": start_at.isoformat() if start_at else None,
            "end_at": end_at.isoformat() if end_at else None,
        },
    )
    return job


def get_job(session: Session, job_id: int) -> Job:
    job: Job | None = session.get(entity=Job, ident=job_id, populate_existing=True)
    if job is None:
        raise NotFoundError(what="job", id=job_id)
    return job


def list_jobs(session: Session, exam_id: int | None = None, active: bool = False) -> Sequence[Job]:
    """Newest first. `active`: only those not finished (what a progress view shows)."""
    statement = select(Job).order_by(Job.id.desc())
    if exam_id is not None:
        statement = statement.where(Job.exam_id == exam_id)
    if active:
        statement = statement.where(Job.status.not_in([s.value for s in FINISHED]))
    return session.scalars(statement=statement).all()


def exam_jobs(session: Session, exam_id: int, type: str) -> Sequence[Job]:
    """The exam's jobs of one type, newest first."""
    return [job for job in list_jobs(session, exam_id) if job.type == type]


def unfinished_jobs(session: Session, exam_id: int, type: str) -> Sequence[Job]:
    """The exam's jobs of one type still on their way, newest first."""
    return [job for job in list_jobs(session, exam_id, active=True) if job.type == type]


def grading_jobs(session: Session, exam_id: int) -> Sequence[Job]:
    """The exam's jobs still on their way that can bring new grades, newest first."""
    kinds: set[str] = {GRADE_JOB, REGRADE_JOB, REGRADE_EXERCISE_JOB}
    return [job for job in list_jobs(session, exam_id, active=True) if job.type in kinds]


def pause_job(session: Session, job_id: int) -> Job:
    """A running job finishes the items it has started, then pauses; a queued one pauses at
    once. 409 `job_not_pausable` otherwise."""
    job: Job = get_job(session, job_id)
    match job.status:
        case JobStatus.RUNNING:
            new = JobStatus.PAUSING
        case JobStatus.QUEUED:
            new = JobStatus.PAUSED
        case _:
            raise ConflictError(
                code="job_not_pausable",
                message=f"A {job.status} job can't be paused",
                ids=[job_id],
            )
    return _change(session, job, new, pause_reason=PauseReason.MANUAL.value, action="paused")


def resume_job(session: Session, job_id: int) -> Job:
    """A paused job is queued again and continues with the items not done yet. Resuming by
    hand runs it until it's done: an end time it had no longer applies."""
    job: Job = get_job(session, job_id)
    if job.status != JobStatus.PAUSED:
        raise ConflictError(
            code="job_not_resumable",
            message=f"A {job.status} job can't be resumed",
            ids=[job_id],
        )
    return _change(
        session,
        job,
        JobStatus.QUEUED,
        pause_reason=None,
        resume_after=None,
        end_at=None,
        action="resumed",
    )


def schedule_job(
    session: Session, job_id: int, start_at: datetime | None, end_at: datetime | None
) -> Job:
    """A waiting or paused job gets a new start time (None: now) and end time (None: runs
    until it's done), e.g. the next night after it paused at its end time. It continues with
    what isn't done yet. 409 `job_not_schedulable` while it runs or once it ended."""
    job: Job = get_job(session, job_id)
    if job.status not in (JobStatus.SCHEDULED, JobStatus.PAUSED):
        raise ConflictError(
            code="job_not_schedulable",
            message=f"A {job.status} job can't get a new time",
            ids=[job_id],
        )
    return _change(
        session,
        job,
        _waiting_status(start_at, end_at),
        pause_reason=None,
        resume_after=None,
        start_at=start_at,
        end_at=end_at,
        action="scheduled",
    )


def _waiting_status(start_at: datetime | None, end_at: datetime | None) -> JobStatus:
    """`scheduled` until a future start, else `queued`. 409 `job_end_before_start` unless the
    end time is after the start and in the future."""
    now: datetime = utc_now()
    start: datetime = start_at or now
    if end_at is not None and end_at <= max(start, now):
        raise ConflictError(
            code="job_end_before_start",
            message="The end time must be after the start time and in the future",
        )
    return JobStatus.SCHEDULED if start > now else JobStatus.QUEUED


def cancel_job(session: Session, job_id: int) -> Job:
    """A running job finishes the items it has started, then ends as cancelled; a waiting or
    paused one ends at once. What it has done stays done. 409 `job_finished` once it ended."""
    job: Job = get_job(session, job_id)
    if job.status not in CANCELLABLE:
        raise ConflictError(
            code="job_finished", message=f"The job is already {job.status}", ids=[job_id]
        )
    if job.status in (JobStatus.RUNNING, JobStatus.PAUSING):
        return _change(session, job, JobStatus.CANCELLING, action="cancelled")
    return _change(session, job, JobStatus.CANCELLED, finished_at=utc_now(), action="cancelled")


def _change(
    session: Session,
    job: Job,
    new: JobStatus,
    action: str,
    **values: Any,  # noqa: ANN401 -- column values
) -> Job:
    """Set the status (and `values`) only if the worker hasn't changed it meanwhile; else 409
    `job_changed` (the page shows the new state, and the teacher can try again)."""
    old: str = job.status
    changed: int = rows_changed(
        session,
        statement=update(Job)
        .where(Job.id == job.id, Job.status == old)
        .values(status=new.value, updated_at=utc_now(), **values),
    )
    if changed == 0:
        session.rollback()
        raise ConflictError(
            code="job_changed",
            message="The job changed meanwhile; look at its new state and try again",
            ids=[job.id],
        )
    audit.record(session, entity=job, action=action, payload={"from": old, "to": new.value})
    session.commit()
    return get_job(session, job.id)
