"""/api/forms/{form_id}/exercises and /api/exercises: the exercises of an exam form and their
rubric versions."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field

from trace_app.api.common import IdsIn, Markdown
from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.db.models.exam import Exercise
from trace_app.domain import markdown
from trace_app.domain.points import Points, PositivePoints
from trace_app.domain.rubric import Problem, Rubric
from trace_app.services import exercises

router = APIRouter(tags=["exercises"], responses=ERROR_RESPONSES)

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
"""As printed on the exam, e.g. "2a"; unique within the form, ignoring case."""
Title = Annotated[str, StringConstraints(max_length=80)]
"""Short, e.g. "Schleifen"; empty means none."""


class NewExerciseIn(BaseModel):
    label: Label | None = None
    """None: the number after the highest numeric label."""
    title: Title | None = None
    task: Markdown = ""
    max_points: PositivePoints
    point_step: PositivePoints | None = None
    """None: the exam's point step setting."""
    sample_solution: Markdown = ""


class ExerciseIn(BaseModel):
    label: Label
    title: Title | None
    task: Markdown
    max_points: PositivePoints
    """A multiple of the point step (409 `max_points_off_step` otherwise)."""
    point_step: PositivePoints
    sample_solution: Markdown


class LabelSuggestionOut(BaseModel):
    label: str


class ExerciseOrderIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=200)
    """Every exercise of the form, once, in the new order."""


class RubricVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version: int
    rubric: Rubric
    origin: Literal["structured", "drafted_from_text", "imported"]
    confirmed_at: datetime | None
    """None: the draft."""
    updated_at: datetime


class ExerciseSummaryOut(BaseModel):
    """For the exam's overview; GET /api/exercises/{id} has everything."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    label: str
    title: str | None
    task_start: str
    """The start of the task as plain text, for lists without a title."""
    max_points: Points
    point_step: Points
    rubric_ready: bool
    """A confirmed rubric that fits the points: grading can start."""
    has_draft: bool


class ExerciseOut(ExerciseSummaryOut):
    form_id: int
    exam_id: int
    task: str
    sample_solution: str
    rubric_versions: list[RubricVersionOut]
    """Oldest first; the last one may be the draft."""
    rubric_problems: list[Problem]
    """What keeps the draft (or else the confirmed rubric) from fitting the exercise."""

    @computed_field
    @property
    def task_html(self) -> str:
        """The task as it will look in the reports."""
        return markdown.to_html(text=self.task)

    @computed_field
    @property
    def sample_solution_html(self) -> str:
        return markdown.to_html(text=self.sample_solution)


@router.post(path="/forms/{form_id}/exercises", status_code=status.HTTP_201_CREATED)
def create_exercise(form_id: int, body: NewExerciseIn, session: SessionDep) -> ExerciseOut:
    """The form's new last exercise, with a first rubric draft. Only in setup."""
    exercise: Exercise = exercises.create_exercise(
        session,
        form_id,
        label=body.label,
        title=body.title,
        task=body.task,
        max_points=body.max_points,
        point_step=body.point_step,
        sample_solution=body.sample_solution,
    )
    return ExerciseOut.model_validate(obj=exercise)


@router.get(path="/forms/{form_id}/exercise-label-suggestion")
def suggest_exercise_label(form_id: int, session: SessionDep) -> LabelSuggestionOut:
    """The label a new exercise gets unless another is typed: the next number."""
    return LabelSuggestionOut(label=exercises.suggest_label(session, form_id))


@router.post(path="/forms/{form_id}/exercise-order", status_code=status.HTTP_204_NO_CONTENT)
def reorder_exercises(form_id: int, body: ExerciseOrderIn, session: SessionDep) -> None:
    """Labels stay as they are; 409 `exercise_order_mismatch` unless every exercise of the
    form is listed once."""
    exercises.reorder_exercises(session, form_id, exercise_ids=body.ids)


@router.get(path="/exercises/{exercise_id}")
def get_exercise(exercise_id: int, session: SessionDep) -> ExerciseOut:
    return ExerciseOut.model_validate(obj=exercises.get_exercise(session, exercise_id))


@router.put(path="/exercises/{exercise_id}")
def edit_exercise(exercise_id: int, body: ExerciseIn, session: SessionDep) -> ExerciseOut:
    """Only in setup. New points that break the confirmed rubric start a draft from it."""
    exercise: Exercise = exercises.edit_exercise(
        session,
        exercise_id,
        label=body.label,
        title=body.title,
        task=body.task,
        max_points=body.max_points,
        point_step=body.point_step,
        sample_solution=body.sample_solution,
    )
    return ExerciseOut.model_validate(obj=exercise)


@router.post(path="/exercises/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_exercises(body: IdsIn, session: SessionDep) -> None:
    """With their rubric versions; all or none, only in setup."""
    exercises.delete_exercises(session, exercise_ids=body.ids)


@router.put(path="/exercises/{exercise_id}/rubric-draft")
def save_rubric_draft(exercise_id: int, body: Rubric, session: SessionDep) -> ExerciseOut:
    """Replaces the draft (saved as you type, unfinished is fine); without a draft, starts
    the next version."""
    exercise: Exercise = exercises.save_rubric_draft(session, exercise_id, rubric=body)
    return ExerciseOut.model_validate(obj=exercise)


@router.post(path="/exercises/{exercise_id}/rubric-draft/confirm")
def confirm_rubric(exercise_id: int, session: SessionDep) -> ExerciseOut:
    """Freezes the draft; 409 `rubric_has_problems` while `rubric_problems` isn't empty."""
    return ExerciseOut.model_validate(obj=exercises.confirm_rubric(session, exercise_id))


@router.post(path="/exercises/{exercise_id}/rubric-draft/discard")
def discard_rubric_draft(exercise_id: int, session: SessionDep) -> ExerciseOut:
    """Back to the confirmed rubric; 409 `rubric_draft_is_only_version` without one."""
    return ExerciseOut.model_validate(obj=exercises.discard_rubric_draft(session, exercise_id))
