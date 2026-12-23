"""The states of a background job (build plan §3.7) and the rules for moving between them.

```text
scheduled ──(start_at reached)──▶ queued ──▶ running ──▶ done
                                               │   ▲
                         pause (manual,        ▼   │ resume (manual, or resume_after reached)
                         end_at, usage limit)  pausing ──(running items finished)──▶ paused
```

Cancelling works like pausing (`cancelling` until the running items are finished), but the
job ends as `cancelled` and can't be resumed. Results stored before stay stored.
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class JobStatus(StrEnum):
    SCHEDULED = "scheduled"
    """Waits for its start time."""
    QUEUED = "queued"
    """Ready; starts when no other job runs."""
    RUNNING = "running"
    PAUSING = "pausing"
    """No new item starts; the running ones finish, then it's paused."""
    PAUSED = "paused"
    CANCELLING = "cancelling"
    """Like pausing, then cancelled."""
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PauseReason(StrEnum):
    MANUAL = "manual"
    END_TIME = "end_time"
    """The run's end time was reached (e.g. 07:00 after a night run)."""
    USAGE_LIMIT = "usage_limit"
    """The subscription's usage limit; continues by itself at `resume_after`."""
    MISSED_WINDOW = "missed_window"
    """TRACE wasn't running between start and end time (e.g. the laptop was asleep)."""


FINISHED: frozenset[JobStatus] = frozenset({JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED})
"""A finished job never changes again."""

CANCELLABLE: frozenset[JobStatus] = frozenset(
    {JobStatus.SCHEDULED, JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.PAUSING, JobStatus.PAUSED}
)


@dataclass(frozen=True)
class Due:
    """What a waiting job should be now: `status`, and why it's paused if it is."""

    status: JobStatus
    pause_reason: PauseReason | None = None


def scheduled_now(start_at: datetime, end_at: datetime | None, now: datetime) -> Due:
    """A scheduled job: still waiting, ready to start, or too late (its end time passed
    before TRACE could start it, e.g. the laptop slept through the night)."""
    if now < start_at:
        return Due(status=JobStatus.SCHEDULED)
    if end_at is not None and now >= end_at:
        return Due(status=JobStatus.PAUSED, pause_reason=PauseReason.MISSED_WINDOW)
    return Due(status=JobStatus.QUEUED)


def limit_over_now(resume_after: datetime, end_at: datetime | None, now: datetime) -> Due:
    """A job paused by the usage limit: continues once `resume_after` has passed, unless its
    end time has passed meanwhile (then it stays paused, for the end time)."""
    if now < resume_after:
        return Due(status=JobStatus.PAUSED, pause_reason=PauseReason.USAGE_LIMIT)
    if end_at is not None and now >= end_at:
        return Due(status=JobStatus.PAUSED, pause_reason=PauseReason.END_TIME)
    return Due(status=JobStatus.QUEUED)


def after_restart(status: JobStatus) -> JobStatus:
    """A job's status when TRACE starts again. Items that were running when it stopped are
    simply not done yet; jobs skip what's done, so they run again without duplicates."""
    return {
        JobStatus.RUNNING: JobStatus.QUEUED,
        JobStatus.PAUSING: JobStatus.PAUSED,
        JobStatus.CANCELLING: JobStatus.CANCELLED,
    }.get(status, status)
