"""The worker thread: runs one job at a time, item by item (build plan §3.7).

It talks to the rest of TRACE only through the job rows: the teacher's pause or cancel
(services/jobs.py) sets `pausing` or `cancelling`, which the worker reads before it starts the
next item. Items that are running always finish and are stored; a Claude call is never killed.
"""

import logging
import threading
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.job import Job
from trace_app.db.queries import rows_changed
from trace_app.domain.jobs import (
    JobStatus,
    PauseReason,
    after_restart,
    limit_over_now,
    scheduled_now,
)
from trace_app.jobs.handler import Item, JobContext, JobHandler, Plan, UsageLimitReachedError
from trace_app.storage.lock import DataDirNotHeldError

logger: logging.Logger = logging.getLogger(name=__name__)

POLL_SECONDS = 1.0
"""How often an idle worker looks for work (and checks start and end times)."""


class _Stop(StrEnum):
    """Why a running job stops starting new items."""

    PAUSE = "pause"
    CANCEL = "cancel"
    END_TIME = "end_time"
    USAGE_LIMIT = "usage_limit"
    FAILED = "failed"
    SHUTDOWN = "shutdown"
    """TRACE is stopping: the job is queued again and continues at the next start."""


@dataclass
class _Run:
    """What happened while a job ran."""

    stop: _Stop | None = None
    error: str | None = None
    resume_after: datetime | None = None


class JobWorker:
    def __init__(
        self,
        context: JobContext,
        handlers: Mapping[str, JobHandler],
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._context: JobContext = context
        self._handlers: Mapping[str, JobHandler] = handlers
        self._clock: Callable[[], datetime] = clock
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- Starting and stopping (main.py) ----

    def start(self) -> None:
        """Recover from the last stop, then run jobs in a background thread."""
        self.recover()
        self._stopping.clear()
        self._thread = threading.Thread(target=self._loop, name="job-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        """No new items start; waits up to `timeout` seconds for running ones. Whatever is
        still running then can't store its result any more (storage/lock.py) and runs again at
        the next start."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None

    def recover(self) -> int:
        """Jobs left running, pausing or cancelling by the last stop (a crash, or the
        container stopped) become queued, paused or cancelled. Returns how many changed."""
        with self._session() as session:
            jobs = session.scalars(
                statement=select(Job).where(
                    Job.status.in_(
                        [
                            JobStatus.RUNNING.value,
                            JobStatus.PAUSING.value,
                            JobStatus.CANCELLING.value,
                        ]
                    )
                )
            ).all()
            for job in jobs:
                new: JobStatus = after_restart(JobStatus(job.status))
                logger.info("Job %d (%s): %s at startup -> %s", job.id, job.type, job.status, new)
                job.status = new.value
                if new == JobStatus.CANCELLED:
                    job.finished_at = self._clock()
            session.commit()
            return len(jobs)

    # ---- The loop ----

    def _loop(self) -> None:
        while not self._stopping.is_set():
            try:
                ran: bool = self.run_next()
            except DataDirNotHeldError:
                logger.warning("Jobs stop here: TRACE may not store anything any more")
                return
            except Exception:
                logger.exception("Job worker error; trying again shortly")
                ran = False
            if not ran:
                self._stopping.wait(timeout=POLL_SECONDS)

    def run_next(self) -> bool:
        """Start scheduled jobs whose time has come, then run the oldest queued job until it's
        done, paused or failed. False if there was nothing to run. Tests call this directly."""
        self._update_waiting()
        with self._session() as session:
            job_id: int | None = session.scalar(
                statement=select(Job.id)
                .where(Job.status == JobStatus.QUEUED.value)
                .order_by(Job.id)
                .limit(1)
            )
        if job_id is None:
            return False
        self._run(job_id)
        return True

    def _update_waiting(self) -> None:
        """Scheduled jobs whose start time has come, jobs waiting out a usage limit, and queued
        jobs whose end time has passed before they could start."""
        now: datetime = self._clock()
        with self._session() as session:
            for job in session.scalars(
                statement=select(Job).where(Job.status == JobStatus.SCHEDULED.value)
            ).all():
                if job.start_at is not None:
                    due = scheduled_now(start_at=job.start_at, end_at=job.end_at, now=now)
                    self._set(session, job, due.status, pause_reason=_value(due.pause_reason))
            for job in session.scalars(
                statement=select(Job).where(
                    Job.status == JobStatus.PAUSED.value,
                    Job.pause_reason == PauseReason.USAGE_LIMIT.value,
                )
            ).all():
                if job.resume_after is not None:
                    due = limit_over_now(resume_after=job.resume_after, end_at=job.end_at, now=now)
                    self._set(session, job, due.status, pause_reason=_value(due.pause_reason))
            for job in session.scalars(
                statement=select(Job).where(Job.status == JobStatus.QUEUED.value, Job.end_at <= now)
            ).all():
                self._set(session, job, JobStatus.PAUSED, pause_reason=PauseReason.END_TIME.value)
            session.commit()

    # ---- Running one job ----

    def _run(self, job_id: int) -> None:
        started: tuple[JobHandler, dict[str, Any], Plan] | str | None = self._start(job_id)
        if isinstance(started, str):
            # Only now, with the session closed: it would hold the database's write lock.
            self._end(job_id, JobStatus.FAILED, error=started)
            return
        if started is None:
            return  # paused, cancelled or deleted just now
        handler, payload, plan = started
        run: _Run = self._run_items(job_id, handler, payload, iter(plan.pending))
        if run.stop is None and plan.then:  # every pending item is done: the second stage
            run = self._run_items(job_id, handler, payload, iter(plan.then))
        self._conclude(job_id, handler, run)

    def _start(self, job_id: int) -> tuple[JobHandler, dict[str, Any], Plan] | str | None:
        """queued → running, and the plan. The error if that fails; None if the job isn't
        queued any more."""
        with self._session() as session:
            if not self._compare_and_set(
                session, job_id, JobStatus.QUEUED, JobStatus.RUNNING, pause_reason=None
            ):
                return None
            session.commit()
            job: Job | None = session.get(entity=Job, ident=job_id)
            if job is None:
                return None
            handler: JobHandler | None = self._handlers.get(job.type)
            if handler is None:
                return f"Unknown job type {job.type!r}"
            try:
                plan: Plan = handler.plan(self._context, session, job)
            except Exception as error:
                logger.exception("Job %d (%s): planning failed", job_id, job.type)
                return str(error) or type(error).__name__
            job.total = plan.total
            job.done = plan.total - len(plan.pending) - len(plan.then)
            session.commit()
            logger.info(
                "Job %d (%s): %d of %d items to do",
                job_id,
                job.type,
                len(plan.pending) + len(plan.then),
                plan.total,
            )
            return handler, dict(job.payload), plan

    def _run_items(
        self, job_id: int, handler: JobHandler, payload: dict[str, Any], items: Iterator[Item]
    ) -> _Run:
        """Keep up to `handler.concurrency` items running; before each new one, check whether
        to stop. Every finished item counts as done at once."""
        run = _Run()
        running: set[Future[None]] = set()
        with ThreadPoolExecutor(
            max_workers=max(1, handler.concurrency), thread_name_prefix=f"job-{job_id}"
        ) as executor:
            while True:
                while run.stop is None and len(running) < max(1, handler.concurrency):
                    try:
                        item: Item = next(items)
                    except StopIteration:
                        break  # nothing left to start: no reason to stop, the job is done
                    run.stop = self._stop_requested(job_id)
                    if run.stop is not None:
                        break  # the item isn't started; the next plan lists it again
                    running.add(
                        executor.submit(handler.run_item, self._context, job_id, payload, item)
                    )
                if not running:
                    return run
                finished, running = wait(running, return_when=FIRST_COMPLETED)
                for future in finished:
                    self._count(job_id, future, run)

    def _count(self, job_id: int, future: Future[None], run: _Run) -> None:
        error: BaseException | None = future.exception()
        if error is None:
            with self._session() as session:
                session.execute(
                    statement=update(Job)
                    .where(Job.id == job_id)
                    .values(done=Job.done + 1, updated_at=self._clock())
                )
                session.commit()
        elif isinstance(error, DataDirNotHeldError):
            run.stop = _Stop.SHUTDOWN  # the item isn't stored and runs again at the next start
        elif isinstance(error, UsageLimitReachedError):
            if run.stop != _Stop.FAILED:  # a failure wins: the job ends
                run.stop = _Stop.USAGE_LIMIT
                run.resume_after = error.resume_after
        else:
            logger.error("Job %d: an item failed", job_id, exc_info=error)
            if run.error is None:  # the first failure is the job's error
                run.stop = _Stop.FAILED
                run.error = str(error) or type(error).__name__

    def _stop_requested(self, job_id: int) -> _Stop | None:
        """Whether to stop starting new items: the teacher paused or cancelled, the end time
        has come, or TRACE is stopping."""
        if self._stopping.is_set():
            return _Stop.SHUTDOWN
        with self._session() as session:
            job: Job | None = session.get(entity=Job, ident=job_id)
            if job is None:
                return _Stop.CANCEL  # the exam was deleted with its jobs
            if job.status == JobStatus.PAUSING:
                return _Stop.PAUSE
            if job.status == JobStatus.CANCELLING:
                return _Stop.CANCEL
            if job.end_at is not None and self._clock() >= job.end_at:
                return _Stop.END_TIME
        return None

    def _conclude(self, job_id: int, handler: JobHandler, run: _Run) -> None:
        """After the last running item: done, failed, or settled (paused, cancelled, queued
        again)."""
        match run.stop:
            case None:
                self._finish(job_id, handler)
            case _Stop.FAILED:
                self._end(job_id, JobStatus.FAILED, error=run.error)
            case _:
                self._settle(job_id, run)

    def _settle(self, job_id: int, run: _Run) -> None:
        """The job stopped starting items; it ends as its row says now, not as it said when
        the worker stopped: the teacher may have cancelled a pausing job meanwhile, or paused
        while TRACE was stopping. Their pause or cancel wins over the worker's own reasons
        (end time, usage limit, TRACE stopping), which apply to a job still running."""
        with self._session() as session:  # the write lock at once: nobody changes it between
            job: Job | None = session.get(entity=Job, ident=job_id)
            if job is None:
                return  # deleted with its exam
            status = JobStatus(job.status)
            new: JobStatus = after_restart(status)  # pausing → paused, cancelling → cancelled
            values: dict[str, Any] = {}
            if status == JobStatus.RUNNING:
                match run.stop:
                    case _Stop.END_TIME:
                        new = JobStatus.PAUSED
                        values.update(pause_reason=PauseReason.END_TIME.value)
                    case _Stop.USAGE_LIMIT:
                        new = JobStatus.PAUSED
                        values.update(
                            pause_reason=PauseReason.USAGE_LIMIT.value,
                            resume_after=run.resume_after,
                        )
                    case _:
                        pass  # TRACE is stopping: queued, it continues at the next start
            if new == JobStatus.CANCELLED:
                values["finished_at"] = self._clock()
            if new != status:
                self._compare_and_set(session, job_id, status, new, **values)
            session.commit()

    def _finish(self, job_id: int, handler: JobHandler) -> None:
        error: str | None = None
        with self._session() as session:
            job: Job | None = session.get(entity=Job, ident=job_id)
            if job is None:
                return
            try:
                handler.finish(self._context, session, job)
            except Exception as caught:
                logger.exception("Job %d (%s): finishing failed", job_id, job.type)
                error = str(caught) or type(caught).__name__
        # Only now, with the session closed (what `finish` left undone is rolled back): it
        # would hold the database's write lock, and the job could never be marked.
        if error is not None:
            self._end(job_id, JobStatus.FAILED, error=error)
            return
        # Every item is done: done, also if a pause or cancel came in after the last item.
        self._end(job_id, JobStatus.DONE)
        logger.info("Job %d done", job_id)

    # ---- Small helpers ----

    def _session(self) -> Session:
        return self._context.session_factory()

    def _end(self, job_id: int, status: JobStatus, error: str | None = None) -> None:
        self._set_status(job_id, status, error=error, finished_at=self._clock())

    def _set_status(
        self,
        job_id: int,
        status: JobStatus,
        **values: Any,  # noqa: ANN401 -- column values
    ) -> None:
        with self._session() as session:
            session.execute(
                statement=update(Job)
                .where(Job.id == job_id)
                .values(status=status.value, updated_at=self._clock(), **values)
            )
            session.commit()

    def _set(
        self,
        session: Session,
        job: Job,
        status: JobStatus,
        **values: Any,  # noqa: ANN401 -- column values
    ) -> None:
        """Change a waiting job, unless the teacher changed it meanwhile."""
        if status != job.status:
            self._compare_and_set(session, job.id, JobStatus(job.status), status, **values)

    def _compare_and_set(
        self,
        session: Session,
        job_id: int,
        old: JobStatus,
        new: JobStatus,
        **values: Any,  # noqa: ANN401 -- column values
    ) -> bool:
        changed: int = rows_changed(
            session,
            statement=update(Job)
            .where(Job.id == job_id, Job.status == old.value)
            .values(status=new.value, updated_at=self._clock(), **values),
        )
        return changed == 1


def _value(reason: PauseReason | None) -> str | None:
    return reason.value if reason is not None else None
