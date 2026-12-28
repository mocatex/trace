"""A grading run (services/grading.py): pass 1, one answer per item, a few at a time; then the
cohort pass, one exercise per item (services/cohort.py), started once every answer is done.
Afterwards the exam moves on to the review once both are complete."""

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import cohort, grading
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.errors import ConflictError
from trace_app.services.exams import get_exam

TYPE: str = grading.GRADE_JOB
COHORT: str = "cohort"
"""The key of a cohort item: {"cohort": exercise id}."""


class GradeAnswers:
    concurrency: int = 3
    """Answers (or cohort passes) at the same time."""

    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        assert job.exam_id is not None
        exam = get_exam(session, job.exam_id)
        pending: list[Item] = list(grading.to_grade(session, exam))
        then: list[Item] = [{COHORT: exercise_id} for exercise_id in cohort.to_run(session, exam)]
        return Plan(
            total=len(answers_of_exam(session, exam)) + len(then), pending=pending, then=then
        )

    def run_item(self, context: JobContext, job_id: int, payload: JSONObject, item: Item) -> None:
        if context.grader is None:
            raise ConflictError(
                code="grader_unavailable",
                message="The grader set for TRACE isn't available yet",
                ids=[job_id],
            )
        if isinstance(item, dict):
            exercise_id = item[COHORT]
            assert isinstance(exercise_id, int)
            cohort.run_exercise(
                context.session_factory, context.data_dir, context.grader, exercise_id
            )
            return
        assert isinstance(item, int)
        grading.grade_answer(context.session_factory, context.data_dir, context.grader, item)

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        assert job.exam_id is not None
        cohort.finish_run(session, job.exam_id)
