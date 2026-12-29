"""Use cases for the exercises of an exam form and their rubrics.

Adding, removing and reordering exercises is possible only while their exam is in setup;
texts, points and rubrics can change until grading starts. A rubric is a draft until confirmed; a
confirmed version never changes (a database trigger refuses it), editing it starts the next
draft. Saving a draft writes no audit event (it is saved as you type): starting, confirming
and discarding one do.
"""

from collections.abc import Sequence
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from trace_app.db.base import utc_now
from trace_app.db.models.exam import ExamForm, Exercise, RubricVersion
from trace_app.domain.exam_import import next_label
from trace_app.domain.exam_settings import ExamSettings, as_language
from trace_app.domain.json import JSONObject, JSONValue, json_of
from trace_app.domain.names import clean
from trace_app.domain.points import fits_step
from trace_app.domain.rubric import Problem, Rubric, new_rubric
from trace_app.services import audit
from trace_app.services.batch import delete_all_or_nothing, get_all
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_form_content_changeable, check_form_structure_changeable

TEXT_FIELDS: tuple[str, ...] = ("task", "sample_solution")
"""Long Markdown: an "edited" event names them instead of copying them."""


# ---- Exercises --------------------------------------------------------------------------


def get_exercise(session: Session, exercise_id: int) -> Exercise:
    """The exercise with its rubric versions (oldest first; the last may be the draft) and
    its figures."""
    exercise: Exercise | None = session.scalars(
        statement=select(Exercise)
        .where(Exercise.id == exercise_id)
        .options(
            joinedload(Exercise.form),
            selectinload(Exercise.rubric_versions),
            selectinload(Exercise.figures),
        )
        .execution_options(populate_existing=True)  # fresh, even if loaded before
    ).one_or_none()
    if exercise is None:
        raise NotFoundError(what="exercise", id=exercise_id)
    return exercise


def suggest_label(session: Session, form_id: int) -> str:
    """The label a new exercise of the form gets unless another is typed."""
    return _suggest_label(form=_get_form(session, form_id))


def create_exercise(
    session: Session,
    form_id: int,
    label: str | None,
    title: str | None,
    task: str,
    max_points: Decimal,
    point_step: Decimal | None,
    sample_solution: str,
) -> Exercise:
    """A new last exercise of the form, with a first rubric draft. No label: the next
    number; no point step: the exam's setting."""
    form: ExamForm = _get_form(session, form_id)
    check_form_structure_changeable(session, form=form)
    step: Decimal = (
        point_step
        if point_step is not None
        else ExamSettings.model_validate(obj=form.exam.settings).point_step
    )
    label = _suggest_label(form) if label is None else clean(text=label)
    _check_label_free(form, label)
    _check_fits_step(max_points, step)
    exercise = Exercise(
        position=max((e.position for e in form.exercises), default=0) + 1,
        label=label,
        title=_clean_title(title),
        task=task,
        max_points=max_points,
        point_step=step,
        sample_solution=sample_solution,
    )
    form.exercises.append(exercise)
    audit.record(
        session,
        entity=exercise,
        action="created",
        payload={"label": label, "max_points": float(max_points)},
    )
    rubric: Rubric = new_rubric(language=as_language(form.exam.language))
    start_draft(session, exercise, rubric, origin="structured")
    session.commit()
    return get_exercise(session, exercise.id)


def edit_exercise(
    session: Session,
    exercise_id: int,
    label: str,
    title: str | None,
    task: str,
    max_points: Decimal,
    point_step: Decimal,
    sample_solution: str,
) -> Exercise:
    """A change of max points or point step that breaks the confirmed rubric starts a new
    draft from it, which must be fixed and confirmed before grading."""
    exercise: Exercise = get_exercise(session, exercise_id)
    check_form_content_changeable(session, form=exercise.form)
    label = clean(text=label)
    _check_label_free(exercise.form, label, exercise_id=exercise_id)
    _check_fits_step(max_points, point_step)
    old: JSONObject = _fields(exercise)
    if sample_solution != exercise.sample_solution:
        exercise.solution_by_ai = False  # "Written by the AI" until changed
    exercise.label, exercise.title = label, _clean_title(title)
    exercise.task, exercise.sample_solution = task, sample_solution
    exercise.max_points, exercise.point_step = max_points, point_step
    # Saved, so checked: an imported exercise loses its marks, also without a change.
    marked: bool = exercise.needs_check or exercise.points_by_ai
    exercise.needs_check = exercise.points_by_ai = False
    changes: JSONObject = audit.changes(old=old, new=_fields(exercise))
    if not changes:
        if marked:
            session.commit()
        return exercise
    # Taken out of the changes, so the long texts aren't copied into the audit log.
    texts: list[JSONValue] = [f for f in TEXT_FIELDS if changes.pop(f, None) is not None]
    audit.record(
        session, entity=exercise, action="edited", payload=changes | {"texts_changed": texts}
    )
    if {"max_points", "point_step"} & changes.keys():
        _draft_if_rubric_broke(session, exercise)
    session.commit()
    return get_exercise(session, exercise_id)


def mark_checked(session: Session, exercise_id: int) -> Exercise:
    """The teacher opened an imported exercise: "Imported: check" goes away (the proposed
    points stay marked until the exercise is saved)."""
    exercise: Exercise = get_exercise(session, exercise_id)
    if exercise.needs_check:
        exercise.needs_check = False
        session.commit()
    return exercise


def reorder_exercises(session: Session, form_id: int, exercise_ids: Sequence[int]) -> None:
    """`exercise_ids`: every exercise of the form, once, in the new order. Labels stay."""
    form: ExamForm = _get_form(session, form_id)
    check_form_structure_changeable(session, form=form)
    by_id: dict[int, Exercise] = {e.id: e for e in form.exercises}
    if sorted(exercise_ids) != sorted(by_id):
        raise ConflictError(
            code="exercise_order_mismatch",
            message="List every exercise of the form exactly once",
            ids=[form_id],
        )
    old: list[str] = [e.label for e in form.exercises]
    new: list[JSONValue] = [by_id[i].label for i in exercise_ids]
    if old == new:
        return
    for position, exercise_id in enumerate(exercise_ids, start=1):
        by_id[exercise_id].position = position
    audit.record(session, entity=form, action="exercises_reordered", payload={"order": new})
    session.commit()


def delete_exercises(session: Session, exercise_ids: Sequence[int]) -> None:
    """With their rubric versions; all of them or none. The others keep their positions
    (gaps don't matter: positions only sort)."""
    exercises: list[Exercise] = get_all(session, model=Exercise, ids=exercise_ids, what="exercise")
    for exercise in exercises:
        check_form_structure_changeable(session, form=exercise.form)
    delete_all_or_nothing(
        session,
        rows=exercises,
        payload=lambda exercise: {"label": exercise.label},
        blocked=lambda ids: ConflictError(  # from M3 on: answer sheets refer to them
            code="exercise_in_use", message="These exercises can't be deleted", ids=ids
        ),
    )


# ---- Rubrics ----------------------------------------------------------------------------


def save_rubric_draft(session: Session, exercise_id: int, rubric: Rubric) -> Exercise:
    """Replace the draft; without one, start the next version. Unfinished is fine: the
    exercise's `rubric_problems` say what is still wrong."""
    exercise: Exercise = get_exercise(session, exercise_id)
    check_form_content_changeable(session, form=exercise.form)
    draft: RubricVersion | None = exercise.rubric_draft
    if draft is None:
        start_draft(session, exercise, rubric, origin="structured")
    else:
        draft.rubric = json_of(model=rubric)
    session.commit()
    return get_exercise(session, exercise_id)


def confirm_rubric(session: Session, exercise_id: int) -> Exercise:
    """Freeze the draft as the exercise's rubric; only without problems."""
    exercise: Exercise = get_exercise(session, exercise_id)
    check_form_content_changeable(session, form=exercise.form)
    draft: RubricVersion = _draft(exercise)
    found: list[Problem] = exercise.problems_of(version=draft)
    if found:
        raise ConflictError(
            code="rubric_has_problems",
            message=f"The rubric of exercise {exercise.label} has {len(found)} problem(s)",
            ids=[exercise_id],
        )
    draft.confirmed_at = utc_now()
    audit.record(session, entity=draft, action="confirmed", payload={"version": draft.version})
    session.commit()
    return get_exercise(session, exercise_id)


def discard_rubric_draft(session: Session, exercise_id: int) -> Exercise:
    """Back to the confirmed rubric. An exercise without one keeps its draft."""
    exercise: Exercise = get_exercise(session, exercise_id)
    check_form_content_changeable(session, form=exercise.form)
    draft: RubricVersion = _draft(exercise)
    if exercise.confirmed_rubric is None:
        raise ConflictError(
            code="rubric_draft_is_only_version",
            message="The draft is the exercise's only rubric; edit it instead",
            ids=[exercise_id],
        )
    audit.record(
        session,
        entity=exercise,
        action="rubric_draft_discarded",
        payload={"version": draft.version},
    )
    exercise.rubric_versions.remove(draft)  # delete-orphan: deleted at the commit
    session.commit()
    return get_exercise(session, exercise_id)


# ---- Helpers ----------------------------------------------------------------------------


def _get_form(session: Session, form_id: int) -> ExamForm:
    form: ExamForm | None = session.get(entity=ExamForm, ident=form_id)
    if form is None:
        raise NotFoundError(what="form", id=form_id)
    return form


def _suggest_label(form: ExamForm) -> str:
    """The number after the highest leading number: "1", "2a", "2b" → "3"; "Bonus" is skipped."""
    return next_label(taken={e.label for e in form.exercises})


def _check_label_free(form: ExamForm, label: str, exercise_id: int | None = None) -> None:
    """Unique within the form, ignoring case: "2a" and "2A" would be confusing."""
    if any(e.label.casefold() == label.casefold() and e.id != exercise_id for e in form.exercises):
        raise ConflictError(
            code="exercise_label_taken", message=f"This form already has an exercise {label}"
        )


def _check_fits_step(max_points: Decimal, point_step: Decimal) -> None:
    if not fits_step(points=max_points, step=point_step):
        raise ConflictError(
            code="max_points_off_step",
            message=f"{max_points} points is not a multiple of the point step {point_step}",
        )


def start_draft(session: Session, exercise: Exercise, rubric: Rubric, origin: str) -> RubricVersion:
    """The exercise's next rubric version, as a draft (the caller commits)."""
    latest: int = max((v.version for v in exercise.rubric_versions), default=0)
    draft = RubricVersion(version=latest + 1, rubric=json_of(model=rubric), origin=origin)
    exercise.rubric_versions.append(draft)
    audit.record(session, entity=draft, action="draft_started", payload={"version": draft.version})
    return draft


def _draft_if_rubric_broke(session: Session, exercise: Exercise) -> None:
    """After a points change: a draft from the confirmed rubric if it no longer fits."""
    confirmed: RubricVersion | None = exercise.confirmed_rubric
    if exercise.rubric_draft is None and confirmed and exercise.problems_of(version=confirmed):
        rubric: Rubric = Rubric.model_validate(obj=confirmed.rubric)
        start_draft(session, exercise, rubric, origin=confirmed.origin)


def _draft(exercise: Exercise) -> RubricVersion:
    draft: RubricVersion | None = exercise.rubric_draft
    if draft is None:
        raise NotFoundError(what="rubric_draft", id=exercise.id)
    return draft


def _clean_title(title: str | None) -> str | None:
    """Trimmed; empty means none."""
    cleaned: str = clean(text=title or "")
    return cleaned or None


def _fields(exercise: Exercise) -> JSONObject:
    return {
        "label": exercise.label,
        "title": exercise.title,
        "task": exercise.task,
        "max_points": float(exercise.max_points),
        "point_step": float(exercise.point_step),
        "sample_solution": exercise.sample_solution,
    }
