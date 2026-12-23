"""The states of a background job and the rules between them."""

from datetime import UTC, datetime, timedelta

from trace_app.domain.jobs import (
    Due,
    JobStatus,
    PauseReason,
    after_restart,
    limit_over_now,
    scheduled_now,
)

TWO_AM = datetime(2027, 1, 12, 2, 0, tzinfo=UTC)
SEVEN_AM = TWO_AM + timedelta(hours=5)


def test_a_scheduled_job_waits_starts_or_missed_its_window() -> None:
    assert scheduled_now(TWO_AM, SEVEN_AM, now=TWO_AM - timedelta(minutes=1)) == Due(
        JobStatus.SCHEDULED
    )
    assert scheduled_now(TWO_AM, SEVEN_AM, now=TWO_AM) == Due(JobStatus.QUEUED)
    # TRACE started at 06:00, e.g. the laptop woke up late: still in the window.
    assert scheduled_now(TWO_AM, SEVEN_AM, now=SEVEN_AM - timedelta(hours=1)) == Due(
        JobStatus.QUEUED
    )
    assert scheduled_now(TWO_AM, SEVEN_AM, now=SEVEN_AM) == Due(
        JobStatus.PAUSED, PauseReason.MISSED_WINDOW
    )
    # Without an end time it starts whenever TRACE runs again.
    assert scheduled_now(TWO_AM, None, now=TWO_AM + timedelta(days=1)) == Due(JobStatus.QUEUED)


def test_after_a_usage_limit_it_continues_unless_the_end_time_passed() -> None:
    resume_after: datetime = TWO_AM + timedelta(hours=1)

    assert limit_over_now(resume_after, None, now=TWO_AM) == Due(
        JobStatus.PAUSED, PauseReason.USAGE_LIMIT
    )
    assert limit_over_now(resume_after, None, now=resume_after) == Due(JobStatus.QUEUED)
    assert limit_over_now(resume_after, SEVEN_AM, now=SEVEN_AM) == Due(
        JobStatus.PAUSED, PauseReason.END_TIME
    )


def test_after_a_restart_interrupted_jobs_continue_or_end() -> None:
    assert after_restart(JobStatus.RUNNING) == JobStatus.QUEUED
    assert after_restart(JobStatus.PAUSING) == JobStatus.PAUSED
    assert after_restart(JobStatus.CANCELLING) == JobStatus.CANCELLED
    assert after_restart(JobStatus.SCHEDULED) == JobStatus.SCHEDULED
    assert after_restart(JobStatus.DONE) == JobStatus.DONE
