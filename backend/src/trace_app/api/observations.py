"""What the teacher does about the AI's observations in the review (spec §4.6): compare an
exercise's answers criterion by criterion, have it graded again with a comment, or give full
points directly."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, Field, StringConstraints

from trace_app.api.deps import ProviderDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.review import ReviewOut, get_review
from trace_app.db.models.exam import Exam, RubricVersion
from trace_app.domain.exam_settings import ExamSettings
from trace_app.domain.json import JSONObject
from trace_app.domain.points import Points
from trace_app.domain.rubric import Rubric
from trace_app.services import cohort, exercise_regrades, full_points
from trace_app.services.exams import get_exam
from trace_app.services.full_points import FullPoints
from trace_app.services.grading_results import AnswerResult, answers_of_exercise
from trace_app.services.teacher_notes import MAX_NOTE

router = APIRouter(tags=["review"], responses=ERROR_RESPONSES)


class ComparisonPointsOut(BaseModel):
    criterion_id: str
    points: Points
    comment: str


class ComparisonAnswerOut(BaseModel):
    sheet_id: int
    transcription: str
    """What the AI read."""
    breakdown: list[ComparisonPointsOut]
    """The answer's result: the teacher's own points, else the AI's; empty without points."""
    note: str | None
    """The teacher's note on the answer."""


class ComparisonCriterionOut(BaseModel):
    id: str
    description: str
    max_points: Points
    full: int
    """Answers with full points on it."""
    mean: Points | None
    """Average points on it; None without answers."""


class ExerciseComparisonOut(BaseModel):
    """An exercise's answers side by side, by criterion of its rubric."""

    criteria: list[ComparisonCriterionOut]
    scored: int
    """Answers `full` and `mean` count: those with points, without the blank ones."""
    answers: list[ComparisonAnswerOut]
    """By copy number, also blank ones and those without points."""
    clarification: str
    """What the teacher added to the rubric so far; empty: nothing."""
    to_ai: int
    """Answers the AI grades again for everyone: one call each."""
    compares: bool
    """The class is compared again afterwards: one more call."""


@router.get(path="/exercises/{exercise_id}/comparison")
def compare_answers(exercise_id: int, session: SessionDep) -> ExerciseComparisonOut:
    """Every answer to the exercise with its points per criterion, and the class's on each."""
    exercise, results = answers_of_exercise(session, exercise_id)
    exam: Exam = get_exam(session, exercise.form.exam_id)
    version: RubricVersion | None = exercise.confirmed_rubric
    rubric: Rubric = Rubric.model_validate(obj=version.rubric) if version is not None else Rubric()
    breakdowns: dict[int, list[ComparisonPointsOut]] = {
        r.answer.sheet.id: _breakdown(r) for r in results
    }
    scored: list[dict[str, Decimal]] = [
        {item.criterion_id: Decimal(item.points) for item in breakdowns[r.answer.sheet.id]}
        for r in results
        if breakdowns[r.answer.sheet.id] and (r.own is not None or r.state != "blank")
    ]
    to_ai: int = sum(not r.answer.sheet.is_blank for r in results)
    return ExerciseComparisonOut(
        criteria=[
            _criterion(c.id, c.description, c.max_points, [p[c.id] for p in scored if c.id in p])
            for c in rubric.criteria
        ],
        scored=len(scored),
        answers=[
            ComparisonAnswerOut(
                sheet_id=r.answer.sheet.id,
                transcription=r.grade.transcription if r.grade is not None else "",
                breakdown=breakdowns[r.answer.sheet.id],
                note=r.answer.sheet.teacher_note,
            )
            for r in results
        ],
        clarification=rubric.clarification,
        to_ai=to_ai,
        compares=ExamSettings.model_validate(obj=exam.settings).cohort_pass
        and to_ai >= cohort.MIN_ANSWERS,
    )


def _criterion(
    id: str, description: str, maximum: Decimal, points: Sequence[Decimal]
) -> ComparisonCriterionOut:
    return ComparisonCriterionOut(
        id=id,
        description=description,
        max_points=maximum,
        full=sum(p >= maximum for p in points),
        mean=round(sum(points, start=Decimal(0)) / len(points), 2) if points else None,
    )


def _breakdown(result: AnswerResult) -> list[ComparisonPointsOut]:
    items: list[JSONObject] = []
    if result.own is not None:
        items = result.own.breakdown
    elif result.grade is not None:
        items = result.grade.breakdown
    return [
        ComparisonPointsOut(
            criterion_id=str(item.get("criterion_id", "")),
            points=Decimal(str(item.get("points", 0))),
            comment=str(item.get("comment", "")),
        )
        for item in items
    ]


class ExerciseRegradeIn(BaseModel):
    comment: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NOTE)
    ]
    """For everyone: the rubric's whole clarification. For some answers: added to their notes."""
    sheet_ids: list[int] | None = Field(default=None, min_length=1, max_length=5000)
    """None: every answer to the exercise."""


@router.post(path="/exercises/{exercise_id}/regrade", status_code=status.HTTP_201_CREATED)
def regrade_exercise(
    exercise_id: int, body: ExerciseRegradeIn, session: SessionDep, provider: ProviderDep
) -> ReviewOut:
    """The AI grades the exercise again with the teacher's comment, then compares the class
    again. 409 `exercise_regrade_running`, `note_names_student`, `comment_unchanged`,
    `answer_blank`, `note_too_long`, `grader_unavailable`, `exam_not_in_review`."""
    job = exercise_regrades.regrade(
        session,
        exercise_id,
        body.comment,
        body.sheet_ids,
        grader_ready=provider is not None and provider.available,
    )
    assert job.exam_id is not None
    return get_review(job.exam_id, session)


class FullPointsIn(BaseModel):
    criteria: list[str] = Field(min_length=1, max_length=50)
    """By id; all of them: full points on the whole exercise."""
    sheet_ids: list[int] | None = Field(default=None, min_length=1, max_length=5000)
    """None: every answer to the exercise."""
    blank: bool = False
    """Blank answers get the points too."""
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] = ""
    """For the students, instead of the comment on these criteria."""
    observation_id: int | None = None


class FullPointsOut(BaseModel):
    review: ReviewOut
    own_grade_ids: list[int]
    """The points given, to take them back; one per answer that gained some."""


@router.post(path="/exercises/{exercise_id}/full-points", status_code=status.HTTP_201_CREATED)
def give_full_points(exercise_id: int, body: FullPointsIn, session: SessionDep) -> FullPointsOut:
    """Full points on these criteria, as the teacher's own points; nobody loses any. 409
    `criterion_unknown`, `grade_out_of_date`, `nobody_gains`, `exam_not_in_review`."""
    given = full_points.give(
        session,
        exercise_id,
        FullPoints(
            criteria=body.criteria,
            sheet_ids=body.sheet_ids,
            blank=body.blank,
            comment=body.comment,
            observation_id=body.observation_id,
        ),
    )
    exam_id: int = given[0].answer_sheet.submission.exam_id
    return FullPointsOut(review=get_review(exam_id, session), own_grade_ids=[g.id for g in given])


class OwnGradesIn(BaseModel):
    own_grade_ids: list[int] = Field(min_length=1, max_length=5000)


@router.post(path="/exams/{exam_id}/review/own-grades/take-back")
def take_points_back(exam_id: int, body: OwnGradesIn, session: SessionDep) -> ReviewOut:
    """Takes own points back: what the answers had before counts again. 409 `points_replaced`,
    `exam_not_in_review`."""
    full_points.take_back(session, exam_id, body.own_grade_ids)
    return get_review(exam_id, session)
