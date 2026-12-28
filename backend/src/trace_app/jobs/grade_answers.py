"""A grading run (services/grading.py): pass 1, one answer per item, a few at a time; then the
cohort pass, one exercise per item (services/cohort.py), started once every answer is done.
Afterwards the exam moves on to the review once both are complete."""

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.llm.backend import GraderBackend
from trace_app.services import cohort, grading
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.exams import get_exam
from trace_app.services.jobs import GRADE_JOB

TYPE: str = GRADE_JOB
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
        grader: GraderBackend = context.need_grader()
        if isinstance(item, dict):
            exercise_id = item[COHORT]
            assert isinstance(exercise_id, int)
            cohort.run_exercise(context.session_factory, context.data_dir, grader, exercise_id)
            return
        assert isinstance(item, int)
        grading.grade_answer(context.session_factory, context.data_dir, grader, item)

    def finish(self, context: JobContext, session: Session, job: Job) -> None:
        assert job.exam_id is not None
        cohort.finish_run(session, job.exam_id)
