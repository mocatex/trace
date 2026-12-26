"""A grading run: one answer per item, a few at a time (services/grading.py). Afterwards the
exam moves on to the review once every answer has a current result."""

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import grading
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.errors import ConflictError
from trace_app.services.exams import get_exam

TYPE: str = grading.GRADE_JOB


class GradeAnswers:
    concurrency: int = 3
    """Answers graded at the same time. Claude Code (M8) may want fewer."""

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        assert job.exam_id is not None
        exam = get_exam(session, job.exam_id)
        pending: list[int] = grading.to_grade(session, exam)
        return Plan(total=len(answers_of_exam(session, exam)), pending=list(pending))

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        assert isinstance(item, int)
        if context.grader is None:
            raise ConflictError(
                code="grader_unavailable",
                message="The grader set for TRACE isn't available yet",
                ids=[job_id],
            )
        grading.grade_answer(context.session_factory, context.data_dir, context.grader, item)

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        assert job.exam_id is not None
        grading.finish(session, job.exam_id)
