"""/api/forms/{form_id}/exercises, /api/exercises, /api/figures and /api/exercise-notes: the
exercises of an exam form, their rubric versions, their figures and the AI's notes on them."""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Form, Response, UploadFile, status
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
)

from trace_app.api.common import IdsIn, Markdown
from trace_app.api.deps import DataDirDep, SessionDep, SessionsDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.figures import FigureOut, figure_images
from trace_app.db.models.exam import Exercise, ExerciseNote, Figure
from trace_app.domain import markdown
from trace_app.domain.figures import MAX_BYTES, NAME_MAX_LENGTH, task_with_unplaced
from trace_app.domain.points import Points, PositivePoints
from trace_app.domain.rubric import Problem, Rubric
from trace_app.ingestion.exam_material import Box
from trace_app.services import exercise_notes, exercises, figure_source, figures, import_drafts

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
    rubric_empty: bool
    """No confirmed rubric and the draft still empty: "Draft missing rubrics" would draft it."""
    import_id: int | None
    """The AI import that created it; None for one made by hand."""
    needs_check: bool
    """Imported and not opened since: "Imported: check"."""
    points_by_ai: bool
    """The AI proposed its points (none were printed): marked until the exercise is saved."""
    ai_draft: Literal["waiting", "done", "failed"] | None
    """Pass 2 of its import (rubric draft, solution, checks); None for one made by hand."""
    solution_by_ai: bool
    """The AI wrote the sample solution: "Written by the AI: check it" until it is changed."""
    open_note_count: int
    """The AI's notes not yet applied or dismissed."""


class ExerciseNoteOut(BaseModel):
    """What the AI found in the exercise's task, given solution or given marking scheme."""

    id: int
    about: Literal["task", "solution", "rubric"]
    text: str
    """In the exam's language; Markdown."""
    text_html: str
    suggested_solution: str | None
    """The fix: the whole sample solution; None if the note suggests none."""
    suggested_rubric: Rubric | None
    """The fix: the whole rubric; None if the note suggests none."""
    suggested_task: str | None
    """The fix: the whole task; None if the note suggests none."""

    @classmethod
    def of(cls, note: ExerciseNote) -> ExerciseNoteOut:
        fix = note.fix or {}
        solution = fix.get("sample_solution")
        rubric = fix.get("rubric")
        task = fix.get("task")
        return cls.model_validate(
            obj={
                "id": note.id,
                "about": note.about,
                "text": note.text,
                "text_html": markdown.to_html(text=note.text),
                "suggested_solution": None if solution is None else str(solution),
                "suggested_rubric": rubric,
                "suggested_task": None if task is None else str(task),
            }
        )


class ExerciseOut(ExerciseSummaryOut):
    form_id: int
    exam_id: int
    task: str
    sample_solution: str
    rubric_versions: list[RubricVersionOut]
    """Oldest first; the last one may be the draft."""
    rubric_problems: list[Problem]
    """What keeps the draft (or else the confirmed rubric) from fitting the exercise."""
    figures: list[FigureOut]
    """In the order they were added."""
    open_notes: list[ExerciseNoteOut]
    """The AI's notes not yet applied or dismissed, oldest first."""

    @field_validator("open_notes", mode="before")
    @classmethod
    def _notes(cls, value: object) -> object:
        if isinstance(value, list):
            return [
                ExerciseNoteOut.of(note) if isinstance(note, ExerciseNote) else note
                for note in value
            ]
        return value

    @computed_field
    @property
    def task_html(self) -> str:
        """The task as it will look in the reports; figures no text places come at its end."""
        unplaced: list[str] = [figure.name for figure in self.figures if not figure.placed]
        return markdown.to_html(
            text=task_with_unplaced(task=self.task, unplaced=unplaced),
            figures=figure_images(figures=self.figures),
        )

    @computed_field
    @property
    def sample_solution_html(self) -> str:
        return markdown.to_html(
            text=self.sample_solution, figures=figure_images(figures=self.figures)
        )


class FigureAddedOut(BaseModel):
    figure: FigureOut
    exercise: ExerciseOut


class FigureNameIn(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_MAX_LENGTH)
    ]
    """Lowercase letters, digits, - and _ (uppercase is lowered)."""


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
def get_exercise(exercise_id: int, session: SessionDep, sessions: SessionsDep) -> ExerciseOut:
    """A rubric draft that will never come (its job failed) is marked failed first."""
    exercise: Exercise = exercises.get_exercise(session, exercise_id)
    import_drafts.settle_before_reading(session, sessions, exercise.form.exam_id)
    return ExerciseOut.model_validate(obj=exercises.get_exercise(session, exercise_id))


@router.post(path="/exercises/{exercise_id}/checked")
def mark_exercise_checked(exercise_id: int, session: SessionDep) -> ExerciseOut:
    """The teacher opened an imported exercise: "Imported: check" goes away."""
    return ExerciseOut.model_validate(obj=exercises.mark_checked(session, exercise_id))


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


# ---- Figures ----------------------------------------------------------------------------


@router.post(path="/exercises/{exercise_id}/figures", status_code=status.HTTP_201_CREATED)
def add_figure(
    exercise_id: int,
    file: UploadFile,
    session: SessionDep,
    data_dir: DataDirDep,
    origin: Annotated[Literal["upload", "pasted"], Form()] = "upload",
) -> FigureAddedOut:
    """A PNG, JPEG or WebP picture up to 10 MB (409 `figure_format_not_supported`,
    `figure_too_large` or `figure_unreadable` otherwise). Named after the file; a pasted
    picture fig-1, fig-2, … Only in setup."""
    figure: Figure = figures.add_figure(
        session,
        data_dir,
        exercise_id,
        data=_read(file),
        file_name=file.filename,
        origin=origin,
    )
    exercise: Exercise = exercises.get_exercise(session, exercise_id)
    return FigureAddedOut(
        figure=FigureOut.model_validate(obj=figure),
        exercise=ExerciseOut.model_validate(obj=exercise),
    )


@router.put(path="/figures/{figure_id}")
def rename_figure(figure_id: int, body: FigureNameIn, session: SessionDep) -> ExerciseOut:
    """Task and sample solution follow the new name. 409 `figure_name_invalid` or
    `figure_name_taken`."""
    return ExerciseOut.model_validate(obj=figures.rename_figure(session, figure_id, body.name))


@router.put(path="/figures/{figure_id}/picture")
def replace_figure_picture(
    figure_id: int, file: UploadFile, session: SessionDep, data_dir: DataDirDep
) -> ExerciseOut:
    """A new picture under the same name; the same checks as adding one."""
    exercise: Exercise = figures.replace_picture(session, data_dir, figure_id, data=_read(file))
    return ExerciseOut.model_validate(obj=exercise)


class DraftRequestIn(BaseModel):
    scheme: Annotated[str, StringConstraints(max_length=import_drafts.SCHEME_MAX_LENGTH)] = ""
    """The teacher's marking scheme in plain text; empty: from task and sample solution."""


class DraftsStartedOut(BaseModel):
    count: int
    """How many exercises the AI drafts."""


@router.post(path="/exercises/{exercise_id}/ai-draft")
def request_ai_draft(exercise_id: int, body: DraftRequestIn, session: SessionDep) -> ExerciseOut:
    """The AI drafts the rubric in the background (`ai_draft` "waiting", then "done" or
    "failed"); it fills an empty draft, otherwise its rubric comes as a note. 409
    `draft_running`."""
    exercise: Exercise = import_drafts.request_draft(session, exercise_id, scheme=body.scheme)
    return ExerciseOut.model_validate(obj=exercise)


@router.post(path="/forms/{form_id}/ai-drafts")
def request_missing_ai_drafts(form_id: int, session: SessionDep) -> DraftsStartedOut:
    """The AI drafts every exercise of the form whose rubric is still empty. 409
    `nothing_to_draft`."""
    return DraftsStartedOut(count=import_drafts.request_missing_drafts(session, form_id))


class AreaInOut(BaseModel):
    """Of a page, as shares of its width and height (0 top left, 1 bottom right)."""

    left: float = Field(ge=0, le=1)
    top: float = Field(ge=0, le=1)
    right: float = Field(ge=0, le=1)
    bottom: float = Field(ge=0, le=1)


class FigureSourceOut(BaseModel):
    page: int
    """From 1, over all pages of the import's files."""
    area: AreaInOut
    """Where the figure was cut from."""
    page_count: int


class FigureSourceIn(BaseModel):
    page: int = Field(ge=1)
    area: AreaInOut


@router.get(path="/figures/{figure_id}/source")
def get_figure_source(figure_id: int, session: SessionDep, data_dir: DataDirDep) -> FigureSourceOut:
    """The page an imported figure was cut from and its area there. 409
    `figure_without_source` for any other figure."""
    found = figure_source.get_source(session, data_dir, figure_id)
    box: Box = found.box
    return FigureSourceOut(
        page=found.page,
        area=AreaInOut(left=box.left, top=box.top, right=box.right, bottom=box.bottom),
        page_count=found.page_count,
    )


@router.get(path="/figures/{figure_id}/source/pages/{page}", include_in_schema=False)
def figure_source_page(
    figure_id: int, page: int, session: SessionDep, data_dir: DataDirDep
) -> Response:
    """A page of the figure's import as a PNG; the import's files never change."""
    data: bytes = figure_source.source_page(session, data_dir, figure_id, page)
    return Response(
        content=data, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"}
    )


@router.put(path="/figures/{figure_id}/source")
def recut_figure(
    figure_id: int, body: FigureSourceIn, session: SessionDep, data_dir: DataDirDep
) -> ExerciseOut:
    """Cut the figure again from the page as drawn, its white margins trimmed. 409
    `figure_without_source`, `figure_page_invalid` or `figure_area_invalid`."""
    area: AreaInOut = body.area
    box = Box(area.left, area.top, area.right, area.bottom)
    exercise: Exercise = figure_source.recut(session, data_dir, figure_id, body.page, box)
    return ExerciseOut.model_validate(obj=exercise)


@router.post(path="/figures/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_figures(body: IdsIn, session: SessionDep) -> None:
    """All or none, only in setup. Texts that place them show a "missing figure" note."""
    figures.delete_figures(session, figure_ids=body.ids)


@router.post(path="/exercise-notes/{note_id}/apply")
def apply_note(note_id: int, session: SessionDep) -> ExerciseOut:
    """Put the note's fix in (sample solution, or the rubric draft); undone by reopen."""
    return ExerciseOut.model_validate(obj=exercise_notes.apply_note(session, note_id))


@router.post(path="/exercise-notes/{note_id}/dismiss")
def dismiss_note(note_id: int, session: SessionDep) -> ExerciseOut:
    return ExerciseOut.model_validate(obj=exercise_notes.dismiss_note(session, note_id))


@router.post(path="/exercise-notes/{note_id}/reopen")
def reopen_note(note_id: int, session: SessionDep) -> ExerciseOut:
    """Undo apply or dismiss: the note is open again, an applied fix taken back."""
    return ExerciseOut.model_validate(obj=exercise_notes.reopen_note(session, note_id))


def _read(file: UploadFile) -> bytes:
    """At most one byte more than allowed: enough to tell that it's too large."""
    return file.file.read(MAX_BYTES + 1)
