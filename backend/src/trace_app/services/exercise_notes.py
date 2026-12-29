"""The AI's notes on an imported exercise (pass 2 of the import, spec §4.1): apply a note's fix,
dismiss a note, or undo either (`reopen`). Nothing changes without the teacher."""

from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exercise, ExerciseNote, RubricVersion
from trace_app.domain.exam_settings import as_language
from trace_app.domain.json import JSONObject, JSONValue, json_of
from trace_app.domain.rubric import Rubric, new_rubric
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_form_content_changeable
from trace_app.services.exercises import get_exercise, start_draft


def apply_note(session: Session, note_id: int) -> Exercise:
    """Put the note's fix in: the task, the sample solution (one the AI wrote is marked
    "Written by the AI"), or the rubric draft (started if there is none). What it replaces is
    kept, for `reopen`."""
    note: ExerciseNote = _open_note(session, note_id)
    exercise: Exercise = note.exercise
    check_form_content_changeable(session, form=exercise.form)
    fix: JSONObject | None = note.fix
    if fix is None:
        raise ConflictError(
            code="note_without_fix", message="This note suggests no fix", ids=[note_id]
        )
    note.previous = _current(exercise, fix)
    _put(session, exercise, fix)
    note.resolution = "applied"
    audit.record(session, entity=note, action="applied", payload={"about": note.about})
    session.commit()
    return get_exercise(session, exercise.id)


def dismiss_note(session: Session, note_id: int) -> Exercise:
    note: ExerciseNote = _open_note(session, note_id)
    check_form_content_changeable(session, form=note.exercise.form)
    note.resolution = "dismissed"
    audit.record(session, entity=note, action="dismissed", payload={"about": note.about})
    session.commit()
    return get_exercise(session, note.exercise_id)


def reopen_note(session: Session, note_id: int) -> Exercise:
    """Undo: the note is open again; an applied fix is taken back (what it replaced is put in
    again)."""
    note: ExerciseNote = _get_note(session, note_id)
    exercise: Exercise = note.exercise
    check_form_content_changeable(session, form=exercise.form)
    if note.resolution is None:
        return get_exercise(session, exercise.id)
    if note.resolution == "applied" and note.previous is not None:
        _put(session, exercise, note.previous)
    note.resolution, note.previous = None, None
    audit.record(session, entity=note, action="reopened", payload={"about": note.about})
    session.commit()
    return get_exercise(session, exercise.id)


def _current(exercise: Exercise, fix: JSONObject) -> JSONObject:
    """What the fix replaces, in its shape."""
    if "task" in fix:
        return {"task": exercise.task}
    if "sample_solution" in fix:
        return {"sample_solution": exercise.sample_solution, "by_ai": exercise.solution_by_ai}
    version: RubricVersion | None = exercise.rubric_draft or exercise.confirmed_rubric
    rubric: JSONValue = (
        version.rubric
        if version is not None
        else json_of(model=new_rubric(language=as_language(exercise.form.exam.language)))
    )
    return {"rubric": rubric, "draft": exercise.rubric_draft is not None}


def _put(session: Session, exercise: Exercise, value: JSONObject) -> None:
    if "task" in value:
        exercise.task = str(value["task"])
        return
    if "sample_solution" in value:
        exercise.sample_solution = str(value["sample_solution"])
        exercise.solution_by_ai = value.get("by_ai") is True
        return
    rubric: Rubric = Rubric.model_validate(obj=value["rubric"])
    draft: RubricVersion | None = exercise.rubric_draft
    if value.get("draft") is False and draft is not None and exercise.confirmed_rubric is not None:
        # Undone: there was only the confirmed rubric, so the draft the fix started goes again.
        exercise.rubric_versions.remove(draft)  # delete-orphan: deleted at the commit
        return
    if draft is None:
        start_draft(session, exercise, rubric, origin="imported")
    else:
        draft.rubric = json_of(model=rubric)


def _get_note(session: Session, note_id: int) -> ExerciseNote:
    note: ExerciseNote | None = session.get(entity=ExerciseNote, ident=note_id)
    if note is None:
        raise NotFoundError(what="note", id=note_id)
    return note


def _open_note(session: Session, note_id: int) -> ExerciseNote:
    note: ExerciseNote = _get_note(session, note_id)
    if note.resolution is not None:
        raise ConflictError(
            code="note_resolved",
            message="This note was already applied or dismissed",
            ids=[note_id],
        )
    return note
