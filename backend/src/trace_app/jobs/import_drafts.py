"""Pass 2 of the AI import of exercises: one item per exercise (services/import_drafts.py)."""

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import import_drafts
from trace_app.services.errors import ConflictError

TYPE: str = import_drafts.IMPORT_DRAFT_JOB


class DraftExercises:
    concurrency: int = 3

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        waiting: list[int] = import_drafts.waiting_exercises(
            session, import_id=int(str(job.payload["import_id"]))
        )
        return Plan(total=len(waiting), pending=list(waiting))

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        assert isinstance(item, int)
        if context.preparer is None:
            raise ConflictError(
                code="grader_unavailable",
                message="The AI provider set for TRACE isn't available here",
                ids=[job_id],
            )
        import_drafts.draft_exercise(
            context.session_factory, context.data_dir, context.preparer, item
        )

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        """Nothing to do: each exercise was written as its call returned."""
