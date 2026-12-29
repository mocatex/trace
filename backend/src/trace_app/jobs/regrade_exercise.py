"""Grading an exercise again from the review (services/exercise_regrades.py): its answers whose
grade is out of date, a few at a time as in a grading run, then its cohort pass."""

from typing import override

from sqlalchemy.orm import Session

from trace_app.db.models.job import Job
from trace_app.jobs.grade_answers import COHORT, GradeAnswers
from trace_app.jobs.handler import Item, JobContext, Plan
from trace_app.services import cohort, grading
from trace_app.services.exams import get_exam
from trace_app.services.jobs import REGRADE_EXERCISE_JOB

TYPE: str = REGRADE_EXERCISE_JOB


class RegradeExercise(GradeAnswers):
    @override
    def plan(self, context: JobContext, session: Session, job: Job) -> Plan:
        assert job.exam_id is not None
        exam = get_exam(session, job.exam_id)
        exercise_id = job.payload["exercise_id"]
        sheet_ids = job.payload["sheet_ids"]
        assert isinstance(sheet_ids, list)
        still_open: set[int] = set(grading.to_grade(session, exam))
        # After a pause, those graded before it are done.
        pending: list[Item] = [id for id in sheet_ids if id in still_open]
        then: list[Item] = (
            [{COHORT: exercise_id}] if exercise_id in cohort.to_run(session, exam) else []
        )
        return Plan(total=len(sheet_ids) + len(then), pending=pending, then=then)
