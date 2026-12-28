"""Grading one answer again (services/teacher_notes.py): one item, the answer sheet; graded
even if its result is current, with the teacher's note."""

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import cohort, grading, teacher_notes
from trace_app.services.errors import ConflictError

TYPE: str = teacher_notes.REGRADE_JOB


class RegradeAnswer:
    concurrency: int = 1

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        sheet_id = job.payload["sheet_id"]
        assert isinstance(sheet_id, int)
        return Plan(total=1, pending=[sheet_id], then=[])

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        if context.grader is None:
            raise ConflictError(
                code="grader_unavailable",
                message="The grader set for TRACE isn't available yet",
                ids=[job_id],
            )
        assert isinstance(item, int)
        grading.grade_answer(
            context.session_factory, context.data_dir, context.grader, item, again=True
        )

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        assert job.exam_id is not None
        cohort.finish_run(session, job.exam_id)  # still grading and now complete: to the review
