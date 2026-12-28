"""What a job type provides, and what it gets to work with."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.llm.backend import GraderBackend
from trace_app.services.errors import ConflictError
from trace_app.storage.data_dir import DataDir

type Item = JSONValue
"""One piece of a job's work, e.g. a page number or an answer sheet id."""


@dataclass(frozen=True)
class JobContext:
    """What job handlers work with. Each item opens its own session, so it can run in its
    own thread and commits its result on its own."""

    session_factory: sessionmaker[Session]
    data_dir: DataDir
    read_names: bool = False
    """Read the names of new copies once they're split (the `name_reader` setting)."""
    grader: GraderBackend | None = None
    """Who grades: the AI provider with the model chosen for grading; None while the provider
    can't run here."""
    preparer: GraderBackend | None = None
    """The same provider with the model chosen for preparing exercises (the exam import)."""

    def need_grader(self) -> GraderBackend:
        """409 `grader_unavailable` while the provider can't run here: the job fails."""
        return _available(self.grader)

    def need_preparer(self) -> GraderBackend:
        """Like `need_grader`."""
        return _available(self.preparer)


def _available(backend: GraderBackend | None) -> GraderBackend:
    if backend is None:
        raise ConflictError(
            code="grader_unavailable", message="The AI provider set for TRACE isn't available here"
        )
    return backend


@dataclass(frozen=True)
class Plan:
    """The work of a job when it (re)starts: `total` items, of which `pending` are not done
    yet. A job that restarts skips what's done, so nothing is done twice."""

    total: int
    pending: list[Item] = field(default_factory=list)
    then: list[Item] = field(default_factory=list)
    """Not done yet either, but started only once every pending item has finished (e.g. a
    cohort pass, after the answers it compares). Counted in `total`."""


class UsageLimitReachedError(Exception):
    """The LLM's usage limit is reached: the job pauses and continues at `resume_after`."""

    def __init__(self, resume_after: datetime) -> None:
        super().__init__(f"Usage limit reached; continues at {resume_after.isoformat()}")
        self.resume_after: datetime = resume_after


class JobHandler(Protocol):
    """One job type, e.g. rendering an upload's pages.

    `run_item` must be idempotent and store its result in its own transaction: if TRACE stops
    while an item runs, the item is simply not done, and the next `plan` lists it again.
    """

    concurrency: int
    """How many items may run at the same time (1: one after another)."""

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        """What's to do, looked up again at every (re)start."""
        ...

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        """Do one item. An exception fails the job (after the other running items finished);
        `UsageLimitReachedError` pauses it instead."""
        ...

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        """After the last item, before the job is done (e.g. split a stack into copies)."""
        ...
