"""The teacher's review (spec §4.6): the review set and what was decided, approving AI grades,
and entering own points."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import (
    AnswerDetailOut,
    ExerciseAnswersOut,
    StudentNameOut,
    answer_result,
    exercise_answers_out,
)
from trace_app.api.jobs import JobOut
from trace_app.db.models.exam import Exam
from trace_app.domain.jobs import FINISHED, JobStatus
from trace_app.domain.points import Points
from trace_app.domain.review import OverrideReason, ReviewReason, ReviewState
from trace_app.services import cohort, exercise_regrades, grading_results, matching, review
from trace_app.services.exams import get_exam
from trace_app.services.jobs import REGRADE_EXERCISE_JOB, grading_jobs
from trace_app.services.review import OwnPoints
from trace_app.services.totals import copy_totals

router = APIRouter(tags=["review"], responses=ERROR_RESPONSES)

type Text = Annotated[str, Field(max_length=5000)]


class ReviewItemOut(BaseModel):
    sheet_id: int
    copy_id: int
    exercise_id: int
    grade_id: int
    """The answer's latest AI grade: the one to approve."""
    outcome: str
    """That grade's: "graded", "blank" (approved together) or "failed" (needs own points)."""
    reason: ReviewReason | None
    """Why it's in the review set; None: it isn't, but the teacher decided on it."""
    state: ReviewState


class ReviewOut(BaseModel):
    items: list[ReviewItemOut]
    """By copy and exercise."""
    exercises: list[ExerciseAnswersOut]
    """Form by form, in their order, with every answer and the AI's observations."""
    regrades: list[ExerciseRegradeOut]
    """Exercises being graded again from here."""
    grading: list[JobOut]
    """What else still brings grades (a single answer, a run): the review isn't done before."""
    copies: list[CopyTotalOut]
    """By copy number."""
    absent: list[StudentNameOut]
    """Students without a copy, by name. Shown by name only when the teacher asks for names."""


class CopyTotalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    copy_id: int
    points: Points
    """So far: missing answers are left out."""
    max_points: Points
    missing: int
    """Answers without points yet (to grade by hand, or out of date)."""
    mark: Points | None
    """None while something is missing."""


class ExerciseRegradeOut(BaseModel):
    exercise_id: int
    job: JobOut
    """Not finished yet; or failed, while its answers still wait for their new grade."""


@router.get(path="/exams/{exam_id}/review")
def get_review(exam_id: int, session: SessionDep) -> ReviewOut:
    """The review set, and every other answer the teacher decided on."""
    items: list[ReviewItemOut] = [
        ReviewItemOut(
            sheet_id=entry.sheet.id,
            copy_id=entry.sheet.submission_id,
            exercise_id=entry.sheet.exercise_id,
            grade_id=entry.grade.id,
            outcome=entry.grade.outcome,
            reason=entry.reason,
            state=entry.state,
        )
        for entry in review.review_entries(session, exam_id)
    ]
    exam: Exam = get_exam(session, exam_id)
    cohorts = cohort.states(session, exam)
    answers = grading_results.answers_by_exercise(session, exam)
    return ReviewOut(
        items=items,
        exercises=[
            exercise_answers_out(exercise, answers[exercise.id], cohorts[exercise.id])
            for form in exam.forms_in_use
            for exercise in form.exercises
        ],
        regrades=[
            ExerciseRegradeOut(exercise_id=exercise_id, job=JobOut.model_validate(obj=job))
            for exercise_id, job in exercise_regrades.latest_jobs(session, exam_id).items()
            if job.status not in FINISHED
            or (
                job.status == JobStatus.FAILED
                and (
                    cohorts[exercise_id].state in cohort.OPEN
                    or any(r.state == "stale" for r in answers[exercise_id])
                )
            )
        ],
        grading=[
            JobOut.model_validate(obj=job)
            for job in grading_jobs(session, exam_id)
            if job.type != REGRADE_EXERCISE_JOB
        ],
        copies=[CopyTotalOut.model_validate(obj=t) for t in copy_totals(exam, answers)],
        absent=[
            StudentNameOut(id=s.id, last_name=s.last_name, first_name=s.first_name)
            for s in matching.absent_students(session, exam_id)
        ],
    )


class GradesIn(BaseModel):
    grade_ids: list[int] = Field(min_length=1, max_length=5000)


@router.post(path="/exams/{exam_id}/review/approve")
def approve(exam_id: int, body: GradesIn, session: SessionDep) -> ReviewOut:
    """Approves AI grades, all or none. 409 `grade_replaced`, `grade_out_of_date`,
    `grade_failed`, `answer_has_own_points`, `exam_not_in_review`."""
    review.approve(session, exam_id, body.grade_ids)
    return get_review(exam_id, session)


@router.post(path="/exams/{exam_id}/review/take-back")
def take_back(exam_id: int, body: GradesIn, session: SessionDep) -> ReviewOut:
    """Takes approvals back. 409 `exam_not_in_review`."""
    review.take_back(session, exam_id, body.grade_ids)
    return get_review(exam_id, session)


class SeenIn(BaseModel):
    seen: bool


@router.put(path="/exams/{exam_id}/review/observations/{observation_id}")
def see_observation(
    exam_id: int, observation_id: int, body: SeenIn, session: SessionDep
) -> ReviewOut:
    """The teacher has seen an AI observation, or takes that back. 404 for one of an older
    cohort pass; 409 `exam_not_in_review`."""
    review.see_observation(session, exam_id, observation_id, body.seen)
    return get_review(exam_id, session)


class OwnCriterionIn(BaseModel):
    points: Points
    comment: Text = ""


class OwnGradeIn(BaseModel):
    ai_grade_id: int
    """The AI grade the teacher saw."""
    breakdown: dict[str, OwnCriterionIn]
    """By criterion id: every criterion of the confirmed rubric."""
    feedback: Text = ""
    reason: OverrideReason | None = None
    """Required when the AI's points are changed."""
    note: Text = ""


@router.post(path="/answer-sheets/{sheet_id}/own-grade", status_code=status.HTTP_201_CREATED)
def enter_own_grade(sheet_id: int, body: OwnGradeIn, session: SessionDep) -> AnswerDetailOut:
    """The teacher's own points: the answer's result from now on. 409 `points_invalid`,
    `reason_missing`, `grade_replaced`, `exam_not_in_review`."""
    review.override(
        session,
        sheet_id,
        body.ai_grade_id,
        OwnPoints(
            points={id: Decimal(c.points) for id, c in body.breakdown.items()},
            comments={id: c.comment for id, c in body.breakdown.items()},
            feedback=body.feedback,
            reason=body.reason,
            note=body.note,
        ),
    )
    return answer_result(sheet_id, session)
