"""Pass 1 of the AI import of exercises: the whole material in one item
(services/exam_import.py). When done, it starts pass 2 (jobs/import_drafts.py)."""

from sqlalchemy.orm import Session

from trace_app.db.models.exercise_import import ExerciseImport
from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import exam_import, import_drafts
from trace_app.services.errors import ConflictError

TYPE: str = exam_import.IMPORT_JOB


class ImportExercises:
    concurrency: int = 1

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        import_id: int = int(str(job.payload["import_id"]))
        record: ExerciseImport | None = session.get(entity=ExerciseImport, ident=import_id)
        pending: list[Item] = (
            [import_id] if record is not None and record.finished_at is None else []
        )
        return Plan(total=1, pending=pending)

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        assert isinstance(item, int)
        if context.preparer is None:
            raise ConflictError(
                code="grader_unavailable",
                message="The AI provider set for TRACE isn't available here",
                ids=[job_id],
            )
        exam_import.run_import(context.session_factory, context.data_dir, context.preparer, item)

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        """Start pass 2: per exercise its rubric draft, a solution where none is given, and
        checks of given ones."""
        record: ExerciseImport | None = session.get(
            entity=ExerciseImport, ident=int(str(job.payload["import_id"]))
        )
        if record is not None and record.finished_at is not None:
            import_drafts.start_drafts(session, record)
            session.commit()
