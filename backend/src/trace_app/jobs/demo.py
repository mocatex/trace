"""A demo job that only counts, slowly: to try pausing, resuming and cancelling by hand (dev
tools), and to test the worker."""

import time
from datetime import timedelta

from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.jobs.handler import Item, JobContext, Plan, UsageLimitReachedError

TYPE = "demo"


def payload(count: int, seconds: float) -> JSONObject:
    """`count` items, each taking `seconds`."""
    return {"count": count, "seconds": seconds, "finished": []}


class DemoJob:
    """Item n waits `seconds`, then adds n to the payload's "finished" list: that list is
    what's done, so a restart continues where the last run stopped.

    For tests: `"fail_at": n` makes item n fail; `"limit_at": n` makes it hit a usage limit
    (continue after `"limit_seconds"`), once.
    """

    concurrency: int = 1

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        count: int = _int(job.payload.get("count"))
        finished: set[JSONValue] = set(_list(job.payload.get("finished")))
        return Plan(total=count, pending=[n for n in range(count) if n not in finished])

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        time.sleep(_float(payload.get("seconds")))
        if item == payload.get("fail_at"):
            raise RuntimeError(f"Demo item {item} failed")
        with context.session_factory() as session:
            job: Job = session.get_one(entity=Job, ident=job_id)
            if item == job.payload.get("limit_at") and job.payload.get("limit_hit") is not True:
                job.payload = {**job.payload, "limit_hit": True}
                session.commit()
                seconds: float = _float(job.payload.get("limit_seconds"))
                raise UsageLimitReachedError(resume_after=utc_now() + timedelta(seconds=seconds))
            # A new list (not appended in place), so SQLAlchemy sees the change.
            job.payload = {**job.payload, "finished": [*_list(job.payload.get("finished")), item]}
            session.commit()

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        pass


def _int(value: JSONValue) -> int:
    return value if isinstance(value, int) else 0


def _float(value: JSONValue) -> float:
    return float(value) if isinstance(value, int | float) else 0.0


def _list(value: JSONValue) -> list[JSONValue]:
    return value if isinstance(value, list) else []
