"""Rubric drafts by the AI, one item per exercise (services/import_drafts.py): pass 2 of an
import, and the drafts the teacher asked for."""

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import import_drafts
from trace_app.services.errors import ConflictError

TYPE: str = import_drafts.IMPORT_DRAFT_JOB
REQUESTED_TYPE: str = import_drafts.REQUESTED_DRAFT_JOB


class DraftExercises:
    concurrency: int = 3

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        waiting: list[int] = import_drafts.waiting_exercises(
            session, import_id=int(str(job.payload["import_id"]))
        )
        return Plan(total=len(waiting), pending=list(waiting))

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        assert isinstance(item, int)
        _draft(context, job_id, item, scheme=None)

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        """Nothing to do: each exercise was written as its call returned."""


class RequestedDrafts:
    """The exercises the teacher asked to draft; payload {"exercise_ids", "scheme"}."""

    concurrency: int = 3

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        ids: list[int] = [int(str(i)) for i in _ids(job.payload.get("exercise_ids"))]
        waiting: list[int] = import_drafts.still_waiting(session, ids)
        return Plan(total=len(waiting), pending=list(waiting))

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        assert isinstance(item, int)
        _draft(context, job_id, item, scheme=str(payload.get("scheme") or ""))

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        """Nothing to do: each exercise was written as its call returned."""


def _ids(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _draft(context: JobContext, job_id: int, exercise_id: int, scheme: str | None) -> None:
    if context.preparer is None:
        raise ConflictError(
            code="grader_unavailable",
            message="The AI provider set for TRACE isn't available here",
            ids=[job_id],
        )
    import_drafts.draft_exercise(
        context.session_factory,
        context.data_dir,
        context.preparer,
        exercise_id,
        job_id=job_id,
        scheme=scheme,
    )
