"""The job worker and the job API, with the demo job (it counts; each item is stored)."""

import threading
import time
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from typing import Any, override

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from tests.helpers import create_class, create_course, create_exam, create_module, new_id
from trace_app.config import Settings
from trace_app.db import engine as db_engine
from trace_app.db.base import utc_now
from trace_app.db.engine import create_session_factory
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs import demo
from trace_app.jobs.handler import Item, JobContext, Plan, UsageLimitReachedError
from trace_app.jobs.worker import JobWorker
from trace_app.main import create_app
from trace_app.services import jobs
from trace_app.storage.data_dir import DataDir


class Clock:
    """A clock the test moves forward by hand."""

    def __init__(self) -> None:
        self.now: datetime = utc_now()

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class DemoWithHook(demo.DemoJob):
    """The demo job, calling `hook(item)` after each stored item (e.g. to pause meanwhile)."""

    def __init__(self, hook: Callable[[Item], None], concurrency: int = 1) -> None:
        self.hook: Callable[[Item], None] = hook
        self.concurrency = concurrency

    @override
    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        super().run_item(context, job_id, payload, item)
        self.hook(item)


@pytest.fixture
def clock() -> Clock:
    return Clock()


def worker(
    sessions: sessionmaker[Session],
    settings: Settings,
    clock: Clock,
    hook: Callable[[Item], None] | None = None,
    concurrency: int = 1,
) -> JobWorker:
    handler = DemoWithHook(hook, concurrency) if hook else demo.DemoJob()
    return JobWorker(
        context=JobContext(session_factory=sessions, data_dir=DataDir(root=settings.data_dir)),
        handlers={demo.TYPE: handler},
        clock=clock,
    )


def start_demo(
    sessions: sessionmaker[Session],
    count: int = 5,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
    **extra: Any,  # noqa: ANN401 -- payload values
) -> int:
    with sessions() as session:
        job: Job = jobs.create_job(
            session,
            type=demo.TYPE,
            payload={**demo.payload(count=count, seconds=0), **extra},
            start_at=start_at,
            end_at=end_at,
        )
        session.commit()
        return job.id


def job_of(sessions: sessionmaker[Session], job_id: int) -> Job:
    with sessions() as session:
        return session.get_one(entity=Job, ident=job_id)


def test_a_job_runs_its_items_once_and_is_done(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(sessions, count=5)
    runner: JobWorker = worker(sessions, settings, clock)

    assert runner.run_next()
    assert not runner.run_next()  # nothing left
    job: Job = job_of(sessions, job_id)
    assert (job.status, job.done, job.total) == ("done", 5, 5)
    assert job.payload["finished"] == [0, 1, 2, 3, 4]
    assert job.finished_at is not None


class Staged:
    """Three items, then two that may start only once the first three are finished; each
    records when it starts and ends."""

    concurrency: int = 3

    def __init__(self) -> None:
        self.events: list[str] = []
        self.lock = threading.Lock()

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        return Plan(total=5, pending=[0, 1, 2], then=["a", "b"])

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        with self.lock:
            self.events.append(f"start {item}")
        time.sleep(0.05 if item == 2 else 0.01)  # the last of the first stage ends last
        with self.lock:
            self.events.append(f"end {item}")

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        pass


def test_items_planned_for_later_start_only_once_the_others_are_finished(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    handler = Staged()
    with sessions() as session:
        job_id: int = jobs.create_job(session, type="staged", payload={}).id
        session.commit()
    runner = JobWorker(
        context=JobContext(session_factory=sessions, data_dir=DataDir(root=settings.data_dir)),
        handlers={"staged": handler},
        clock=clock,
    )
    assert runner.run_next()
    first_later: int = handler.events.index("start a")
    assert {"end 0", "end 1", "end 2"} <= set(handler.events[:first_later])
    job: Job = job_of(sessions, job_id)
    assert (job.status, job.done, job.total) == ("done", 5, 5)


def test_after_a_crash_it_continues_without_doing_anything_twice(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(sessions, count=6)
    # As if TRACE was killed while item 3 ran: 0-2 stored, the job still says running.
    with sessions() as session:
        job: Job = session.get_one(entity=Job, ident=job_id)
        job.status, job.done = "running", 3
        job.payload = {**job.payload, "finished": [0, 1, 2]}
        session.commit()
    runner: JobWorker = worker(sessions, settings, clock)

    assert runner.recover() == 1
    assert job_of(sessions, job_id).status == "queued"
    runner.run_next()
    job = job_of(sessions, job_id)
    assert (job.status, job.done, job.total) == ("done", 6, 6)
    assert job.payload["finished"] == [0, 1, 2, 3, 4, 5]


def test_a_pause_lets_the_running_item_finish_then_resume_continues(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(sessions, count=5)

    def pause_during_item_1(item: Item) -> None:
        if item == 1:
            with sessions() as session:
                assert jobs.pause_job(session, job_id).status == "pausing"

    worker(sessions, settings, clock, hook=pause_during_item_1).run_next()
    job: Job = job_of(sessions, job_id)
    assert (job.status, job.pause_reason, job.done) == ("paused", "manual", 2)
    assert job.payload["finished"] == [0, 1]

    with sessions() as session:
        jobs.resume_job(session, job_id)
    worker(sessions, settings, clock).run_next()
    job = job_of(sessions, job_id)
    assert (job.status, job.pause_reason, job.done) == ("done", None, 5)
    assert job.payload["finished"] == [0, 1, 2, 3, 4]


def test_cancel_lets_the_running_item_finish_and_ends_the_job(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(sessions, count=5)

    def cancel_during_item_1(item: Item) -> None:
        if item == 1:
            with sessions() as session:
                assert jobs.cancel_job(session, job_id).status == "cancelling"

    worker(sessions, settings, clock, hook=cancel_during_item_1).run_next()

    job: Job = job_of(sessions, job_id)
    assert (job.status, job.done) == ("cancelled", 2)
    assert job.payload["finished"] == [0, 1]  # what was done stays
    assert job.finished_at is not None


def test_a_cancel_while_pausing_ends_the_job_cancelled(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    """Paused, then cancelled while the last running item still finishes: cancelled."""
    job_id: int = start_demo(sessions, count=5)
    item_1_running = threading.Event()
    paused = threading.Event()

    def pause_then_cancel(item: Item) -> None:
        if item == 0:
            item_1_running.wait(timeout=5)  # both items run before the pause
            with sessions() as session:
                jobs.pause_job(session, job_id)  # the worker stops starting items
            paused.set()
        elif item == 1:
            item_1_running.set()
            paused.wait(timeout=5)
            time.sleep(0.2)  # the worker has seen the pause by now
            with sessions() as session:
                assert jobs.cancel_job(session, job_id).status == "cancelling"

    # Two items at a time: item 1 cancels while item 0 still finishes the pause.
    worker(sessions, settings, clock, hook=pause_then_cancel, concurrency=2).run_next()

    job: Job = job_of(sessions, job_id)
    assert (job.status, job.done) == ("cancelled", 2)
    assert job.finished_at is not None


def test_a_pause_while_trace_stops_stays_a_pause(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    """Paused just as TRACE stops: paused afterwards, not queued to run at the next start."""
    job_id: int = start_demo(sessions, count=5)
    runner: JobWorker | None = None

    def pause_and_stop(item: Item) -> None:
        if item == 1 and runner is not None:
            with sessions() as session:
                jobs.pause_job(session, job_id)
            runner.stop()  # TRACE stops: no new item starts

    runner = worker(sessions, settings, clock, hook=pause_and_stop)
    runner.run_next()

    job: Job = job_of(sessions, job_id)
    assert (job.status, job.pause_reason, job.done) == ("paused", "manual", 2)


def test_a_failing_item_fails_the_job(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(sessions, count=5, fail_at=2)

    worker(sessions, settings, clock).run_next()

    job: Job = job_of(sessions, job_id)
    assert (job.status, job.done, job.error) == ("failed", 2, "Demo item 2 failed")


class TwoAtOnce(demo.DemoJob):
    """Two items at a time; item 0 fails at once, item 1 a moment later with `second`."""

    concurrency = 2

    def __init__(self, second: Exception) -> None:
        self.second: Exception = second

    @override
    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        if item == 0:
            raise RuntimeError("item 0 broke")
        if item == 1:
            time.sleep(0.3)  # after item 0's failure is counted
            raise self.second
        super().run_item(context, job_id, payload, item)


@pytest.mark.parametrize(
    "second",
    [
        RuntimeError("item 1 broke"),
        UsageLimitReachedError(resume_after=utc_now() + timedelta(minutes=10)),
    ],
    ids=["another failure", "a usage limit"],
)
def test_a_failure_wins_and_every_failure_is_logged(
    sessions: sessionmaker[Session],
    settings: Settings,
    clock: Clock,
    caplog: pytest.LogCaptureFixture,
    second: Exception,
) -> None:
    """A usage limit after a failure doesn't turn the failed job into a paused one; a second
    failure is logged too, while the job keeps the first one's message."""
    job_id: int = start_demo(sessions, count=4)
    JobWorker(
        context=JobContext(session_factory=sessions, data_dir=DataDir(root=settings.data_dir)),
        handlers={demo.TYPE: TwoAtOnce(second)},
        clock=clock,
    ).run_next()

    job: Job = job_of(sessions, job_id)
    assert (job.status, job.error, job.done) == ("failed", "item 0 broke", 0)
    logged: list[str] = [
        str(r.exc_info[1]) for r in caplog.records if isinstance(r.exc_info, tuple)
    ]
    expected: list[str] = ["item 0 broke"]
    if isinstance(second, RuntimeError):
        expected.append("item 1 broke")
    assert logged == expected


class FailsAfterWriting(demo.DemoJob):
    """Fails in `plan` or `finish` after its session has read and written: the worker must
    mark the job failed only once that session is closed, which holds the write lock."""

    def __init__(self, fail_in: str) -> None:
        self.fail_in: str = fail_in

    def _fail(self, session: Session, job: Job, step: str) -> None:
        if self.fail_in == step:
            job.payload = {**job.payload, "half_done": True}
            session.flush()
            raise RuntimeError(f"{step} failed")

    @override
    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        self._fail(session, job, step="plan")
        return super().plan(context, session, job)

    @override
    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        self._fail(session, job, step="finish")


@pytest.fixture
def impatient_sessions(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> Iterator[sessionmaker[Session]]:
    """Sessions that wait only 1 s for the write lock: a test that would wait for itself
    fails at once."""
    monkeypatch.setattr(target=db_engine, name="BUSY_TIMEOUT_SECONDS", value=1.0)
    engine: Engine = db_engine.create_db_engine(path=DataDir(root=settings.data_dir).database)
    yield create_session_factory(engine=engine)
    engine.dispose()


@pytest.mark.parametrize("step", ["plan", "finish"])
def test_a_job_failing_in_plan_or_finish_is_marked_failed(
    step: str, impatient_sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    """Else the job stayed "running" until TRACE restarted."""
    sessions: sessionmaker[Session] = impatient_sessions
    job_id: int = start_demo(sessions, count=2)
    runner = JobWorker(
        context=JobContext(session_factory=sessions, data_dir=DataDir(root=settings.data_dir)),
        handlers={demo.TYPE: FailsAfterWriting(fail_in=step)},
        clock=clock,
    )

    runner.run_next()

    job: Job = job_of(sessions, job_id)
    assert (job.status, job.error) == ("failed", f"{step} failed")
    assert "half_done" not in job.payload  # what it wrote was rolled back


def test_a_usage_limit_pauses_and_it_continues_by_itself_later(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(sessions, count=4, limit_at=1, limit_seconds=600)
    runner: JobWorker = worker(sessions, settings, clock)

    runner.run_next()
    job: Job = job_of(sessions, job_id)
    assert (job.status, job.pause_reason, job.done) == ("paused", "usage_limit", 1)
    assert job.resume_after is not None

    assert not runner.run_next()  # too early
    clock.advance(minutes=11)
    assert runner.run_next()
    job = job_of(sessions, job_id)
    assert (job.status, job.done) == ("done", 4)
    assert job.payload["finished"] == [0, 1, 2, 3]


def test_a_scheduled_job_waits_for_its_start_time(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(sessions, start_at=clock.now + timedelta(hours=1))
    runner: JobWorker = worker(sessions, settings, clock)

    assert job_of(sessions, job_id).status == "scheduled"
    assert not runner.run_next()
    clock.advance(hours=1)
    assert runner.run_next()
    assert job_of(sessions, job_id).status == "done"


def test_a_scheduled_job_that_missed_its_window_is_paused(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(
        sessions,
        start_at=clock.now + timedelta(hours=1),
        end_at=clock.now + timedelta(hours=5),
    )
    clock.advance(hours=6)  # the laptop slept through the night

    assert not worker(sessions, settings, clock).run_next()
    job: Job = job_of(sessions, job_id)
    assert (job.status, job.pause_reason, job.done) == ("paused", "missed_window", 0)


def test_the_end_time_pauses_a_running_job_and_resuming_ignores_it(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    job_id: int = start_demo(sessions, count=5, end_at=clock.now + timedelta(hours=5))

    def morning_comes_during_item_1(item: Item) -> None:
        if item == 1:
            clock.advance(hours=5)

    worker(sessions, settings, clock, hook=morning_comes_during_item_1).run_next()
    job: Job = job_of(sessions, job_id)
    assert (job.status, job.pause_reason, job.done) == ("paused", "end_time", 2)

    with sessions() as session:
        assert jobs.resume_job(session, job_id).end_at is None
    worker(sessions, settings, clock).run_next()
    assert job_of(sessions, job_id).status == "done"


def test_stopping_trace_queues_the_running_job_again(
    sessions: sessionmaker[Session], settings: Settings, clock: Clock
) -> None:
    with sessions() as session:
        job: Job = jobs.create_job(
            session, type=demo.TYPE, payload=demo.payload(count=100, seconds=0.05)
        )
        session.commit()
        job_id: int = job.id
    runner: JobWorker = worker(sessions, settings, clock)

    runner.start()  # the real background thread
    deadline: float = time.monotonic() + 5
    while job_of(sessions, job_id).done < 2 and time.monotonic() < deadline:
        time.sleep(0.02)
    runner.stop()

    job = job_of(sessions, job_id)
    assert job.status == "queued"
    assert 2 <= job.done < 100
    assert job.payload["finished"] == list(range(job.done))  # each stored item counted once
    with sessions() as session:  # the rest quickly
        stopped: Job = session.get_one(entity=Job, ident=job_id)
        stopped.payload = {**stopped.payload, "seconds": 0}
        session.commit()
    worker(sessions, settings, clock).run_next()  # the next start of TRACE
    assert job_of(sessions, job_id).payload["finished"] == list(range(100))


def test_a_job_goes_with_its_exam(client: TestClient, sessions: sessionmaker[Session]) -> None:
    course_id: int = create_course(
        client, class_id=create_class(client), module_id=create_module(client), term="HS26"
    )
    exam_id: int = create_exam(client, course_id=course_id)
    with sessions() as session:
        job: Job = jobs.create_job(session, type=demo.TYPE, payload={}, exam_id=exam_id)
        job.status = "paused"  # work going on would hold the deletion up
        session.commit()
        job_id: int = job.id

    assert client.post(url="/api/exams/delete", json={"ids": [exam_id]}).status_code == 204
    [entry] = client.get(url="/api/trash").json()
    assert client.post(url="/api/trash/delete", json={"ids": [entry["id"]]}).status_code == 204
    with sessions() as session:
        assert session.get(entity=Job, ident=job_id) is None


# ---- The API ----


@pytest.fixture
def dev_client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings.model_copy(update={"dev_tools": True}))) as client:
        yield client


def test_pause_resume_and_cancel_through_the_api(
    dev_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    created: Any = dev_client.post(url="/api/dev/demo-job", json={"count": 3}).json()
    job_id: int = new_id(created=created)
    assert (created["status"], created["done"], created["total"]) == ("queued", 0, None)

    paused: Any = dev_client.post(url=f"/api/jobs/{job_id}/pause").json()
    assert (paused["status"], paused["pause_reason"]) == ("paused", "manual")
    assert dev_client.post(url=f"/api/jobs/{job_id}/pause").json()["code"] == "job_not_pausable"
    resumed: Any = dev_client.post(url=f"/api/jobs/{job_id}/resume").json()
    assert (resumed["status"], resumed["pause_reason"]) == ("queued", None)
    cancelled: Any = dev_client.post(url=f"/api/jobs/{job_id}/cancel").json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["finished_at"] is not None

    again = dev_client.post(url=f"/api/jobs/{job_id}/cancel")
    assert (again.status_code, again.json()["code"]) == (409, "job_finished")
    assert dev_client.post(url=f"/api/jobs/{job_id}/resume").json()["code"] == "job_not_resumable"
    assert dev_client.get(url="/api/jobs", params={"active": True}).json() == []
    assert dev_client.get(url=f"/api/jobs/{job_id}").json()["status"] == "cancelled"
    with sessions() as session:
        actions: list[str] = list(
            session.scalars(
                statement=select(AuditEvent.action)
                .where(AuditEvent.entity_type == "job")
                .order_by(AuditEvent.id)
            )
        )
    assert actions == ["created", "paused", "resumed", "cancelled"]


def test_an_end_time_must_come_after_the_start(dev_client: TestClient) -> None:
    now: datetime = utc_now()
    response = dev_client.post(
        url="/api/dev/demo-job",
        json={
            "start_at": (now + timedelta(hours=2)).isoformat(),
            "end_at": (now + timedelta(hours=1)).isoformat(),
        },
    )

    assert (response.status_code, response.json()["code"]) == (409, "job_end_before_start")
    scheduled: Any = dev_client.post(
        url="/api/dev/demo-job", json={"start_at": (now + timedelta(hours=1)).isoformat()}
    ).json()
    assert scheduled["status"] == "scheduled"


def test_a_waiting_or_paused_job_gets_a_new_time(
    dev_client: TestClient, sessions: sessionmaker[Session]
) -> None:
    now: datetime = utc_now()
    url = "/api/jobs/{}/schedule"
    created: Any = dev_client.post(
        url="/api/dev/demo-job",
        json={"count": 3, "start_at": (now + timedelta(hours=1)).isoformat()},
    ).json()
    job_id: int = new_id(created=created)

    # "Start now": no start, no end.
    started: Any = dev_client.post(url=url.format(job_id), json={}).json()
    assert (started["status"], started["start_at"], started["end_at"]) == ("queued", None, None)

    # Paused, then the next night from 02:00 to 06:00 (here: in 20 and 24 hours).
    assert dev_client.post(url=f"/api/jobs/{job_id}/pause").json()["status"] == "paused"
    night: dict[str, str] = {
        "start_at": (now + timedelta(hours=20)).isoformat(),
        "end_at": (now + timedelta(hours=24)).isoformat(),
    }
    scheduled: Any = dev_client.post(url=url.format(job_id), json=night).json()
    assert (scheduled["status"], scheduled["pause_reason"]) == ("scheduled", None)
    assert datetime.fromisoformat(scheduled["start_at"]) == now + timedelta(hours=20)
    assert datetime.fromisoformat(scheduled["end_at"]) == now + timedelta(hours=24)

    # A new time while it waits; an end before the start is refused.
    wrong = dev_client.post(
        url=url.format(job_id),
        json={"start_at": night["end_at"], "end_at": night["start_at"]},
    )
    assert (wrong.status_code, wrong.json()["code"]) == (409, "job_end_before_start")
    assert dev_client.get(url=f"/api/jobs/{job_id}").json()["status"] == "scheduled"

    # Not once it ended.
    assert dev_client.post(url=f"/api/jobs/{job_id}/cancel").json()["status"] == "cancelled"
    late = dev_client.post(url=url.format(job_id), json={})
    assert (late.status_code, late.json()["code"]) == (409, "job_not_schedulable")
    with sessions() as session:
        actions: list[str] = list(
            session.scalars(
                statement=select(AuditEvent.action)
                .where(AuditEvent.entity_type == "job")
                .order_by(AuditEvent.id)
            )
        )
    assert actions == ["created", "scheduled", "paused", "scheduled", "cancelled"]


def test_an_unknown_job_is_404(client: TestClient) -> None:
    response = client.get(url="/api/jobs/999")

    assert (response.status_code, response.json()["code"]) == (404, "job_not_found")
