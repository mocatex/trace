"""Calibration examples (M10 step 2, spec §4.5): the answers the teacher grades by hand before
the run, as worked examples for the AI (which still grades them too, without themselves as an
example). On the Grading step, while the exam is being graded and no run is on its way."""

from decimal import Decimal

from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from trace_app.api.deps import DataDirDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import AnswerResultOut, answer_out
from trace_app.db.models.calibration import CalibrationExample
from trace_app.db.models.exam import Exam
from trace_app.domain.points import Points, PositivePoints
from trace_app.domain.rubric import Rubric
from trace_app.services import calibration, grading_results
from trace_app.services.answer_sheets import answer_of, answers_of_exam
from trace_app.services.exams import get_exam
from trace_app.services.grading_results import AnswerResult

router = APIRouter(tags=["calibration"], responses=ERROR_RESPONSES)


class CriterionOut(BaseModel):
    id: str
    description: str
    max_points: Points


class CalibrationExampleOut(BaseModel):
    id: int
    answer: AnswerResultOut
    """The answer with its pictures and the AI's result (the AI grades it too)."""
    graded: bool
    """Graded on the exercise's confirmed rubric."""
    total: Points | None
    """The teacher's points; None until graded."""
    points: dict[str, Points]
    """By criterion id; empty until graded."""
    comment: str


class ExerciseCalibrationOut(BaseModel):
    exercise_id: int
    form_id: int
    label: str
    title: str | None
    max_points: PositivePoints
    point_step: PositivePoints
    criteria: list[CriterionOut]
    """Of the confirmed rubric, in its order."""
    answers: int
    """Written (not blank) answers."""
    needed: bool
    """Enough written answers for examples (at least 5); without, the exercise gets none."""
    ready: bool
    examples: list[CalibrationExampleOut]


class CalibrationOut(BaseModel):
    on: bool
    """The exam's "Calibration examples" setting."""
    exercises: list[ExerciseCalibrationOut]


@router.get(path="/exams/{exam_id}/calibration")
def get_calibration(exam_id: int, session: SessionDep) -> CalibrationOut:
    """Every exercise with its examples; no exercises while the setting is off."""
    return _out(get_exam(session, exam_id), session)


@router.post(path="/exams/{exam_id}/calibration/suggestions")
def suggest(exam_id: int, session: SessionDep, data_dir: DataDirDep) -> CalibrationOut:
    """Suggests examples for every exercise that needs them and has none yet. 409
    `exam_not_grading`, `calibration_off`, `grading_running`, `not_pseudonymized`."""
    return _out(calibration.suggest_missing(session, data_dir, exam_id), session)


@router.post(path="/calibration-examples/{example_id}/swap")
def swap(example_id: int, session: SessionDep) -> CalibrationExampleOut:
    """Another answer of about the same length instead; its points go. 409 `no_other_answer`
    and those of `suggestions`."""
    return _example_out(session, calibration.swap(session, example_id))


@router.delete(path="/calibration-examples/{example_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove(example_id: int, session: SessionDep) -> None:
    """409 `too_few_examples` (an exercise keeps 2)."""
    calibration.remove(session, example_id)


class ExampleIn(BaseModel):
    points: dict[str, Points]
    """By criterion id: every criterion of the confirmed rubric."""
    comment: str = Field(default="", max_length=2000)


@router.put(path="/calibration-examples/{example_id}")
def grade(example_id: int, body: ExampleIn, session: SessionDep) -> CalibrationExampleOut:
    """The teacher's points per criterion and an optional comment. 409 `points_invalid`."""
    example: CalibrationExample = calibration.grade(
        session, example_id, {k: Decimal(v) for k, v in body.points.items()}, body.comment
    )
    return _example_out(session, example)


def _example_out(
    session: Session, example: CalibrationExample, result: AnswerResult | None = None
) -> CalibrationExampleOut:
    if result is None:
        exam: Exam = get_exam(session, example.exercise.form.exam_id)
        answer = answer_of(session, example.answer_sheet_id)
        [result] = grading_results.answer_results(session, exam, [answer])
    return CalibrationExampleOut(
        id=example.id,
        answer=answer_out(result),
        graded=calibration.is_graded(example, example.exercise),
        total=calibration.points_of(example) if example.breakdown else None,
        points={str(i["criterion_id"]): Decimal(str(i["points"])) for i in example.breakdown},
        comment=example.comment,
    )


def _out(exam: Exam, session: Session) -> CalibrationOut:
    if not calibration.is_on(exam):
        return CalibrationOut(on=False, exercises=[])
    answers = answers_of_exam(session, exam)
    results: dict[int, AnswerResult] = {
        r.answer.sheet.id: r for r in grading_results.answer_results(session, exam, answers)
    }
    exercises: list[ExerciseCalibrationOut] = []
    for found in calibration.overview(session, exam, answers):
        exercise = found.exercise
        version = exercise.confirmed_rubric
        rubric: Rubric | None = (
            Rubric.model_validate(obj=version.rubric) if version is not None else None
        )
        exercises.append(
            ExerciseCalibrationOut(
                exercise_id=exercise.id,
                form_id=exercise.form_id,
                label=exercise.label,
                title=exercise.title,
                max_points=exercise.max_points,
                point_step=exercise.point_step,
                criteria=[]
                if rubric is None
                else [
                    CriterionOut(id=c.id, description=c.description, max_points=c.max_points)
                    for c in rubric.criteria
                ],
                answers=found.answers,
                needed=found.needed,
                ready=found.ready,
                examples=[
                    _example_out(session, e, results.get(e.answer_sheet_id)) for e in found.examples
                ],
            )
        )
    return CalibrationOut(on=True, exercises=exercises)
