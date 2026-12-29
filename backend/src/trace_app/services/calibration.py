"""Calibration examples (M10 step 2, spec §4.5): with the exam's setting on, the teacher grades
2 or 3 answers per exercise by hand before the run, and every grading call of the exercise gets
them as worked examples.

TRACE suggests the answers (domain/calibration.py); the teacher swaps, removes (down to 2) and
grades them, while no run is on its way. The AI grades the examples too, each without itself in
its prompt, and its points count. The examples sent are part of each answer's input version
(services/grading.py): changing one makes the exercise's AI grades out of date, and the next run
grades them again.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.calibration import CalibrationExample
from trace_app.db.models.exam import Exam, Exercise, RubricVersion
from trace_app.domain.calibration import (
    MIN_ANSWERS,
    MIN_EXAMPLES,
    SUGGESTED,
    Candidate,
    replacement,
    suggest,
)
from trace_app.domain.exam_settings import ExamSettings
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.grading import points_problems
from trace_app.domain.rubric import Rubric, differ_only_in_clarification
from trace_app.services import audit, blanks
from trace_app.services.answer_sheets import Answer, answers_of_exam
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_course_active, check_pseudonymized, get_exam
from trace_app.services.jobs import GRADE_JOB, unfinished_jobs
from trace_app.services.released import check_form_open
from trace_app.services.student_names import check_no_names
from trace_app.storage.data_dir import DataDir


def is_on(exam: Exam) -> bool:
    return ExamSettings.model_validate(obj=exam.settings).calibration


def is_graded(example: CalibrationExample, exercise: Exercise) -> bool:
    """Graded on the exercise's confirmed rubric. A new version needs new points, unless it only
    adds the teacher's clarification (which the AI is told to put before the examples)."""
    rubric: RubricVersion | None = exercise.confirmed_rubric
    if rubric is None or not example.breakdown:
        return False
    if example.rubric_version_id == rubric.id:
        return True
    graded_on: RubricVersion | None = next(
        (v for v in exercise.rubric_versions if v.id == example.rubric_version_id), None
    )
    return graded_on is not None and differ_only_in_clarification(graded_on.rubric, rubric.rubric)


def sent_examples(exercise: Exercise) -> list[CalibrationExample]:
    """The examples its grading calls get: graded, and not blank (the teacher may have marked
    the answer blank since); none while the exam's setting is off."""
    if not is_on(exercise.form.exam):
        return []
    return [
        e
        for e in exercise.calibration_examples
        if is_graded(e, exercise) and not e.answer_sheet.is_blank
    ]


def points_of(example: CalibrationExample) -> Decimal:
    return sum((Decimal(str(item["points"])) for item in example.breakdown), Decimal(0))


# ---- What there is ----------------------------------------------------------------------


@dataclass(frozen=True)
class ExerciseCalibration:
    exercise: Exercise
    answers: int
    """Written (not blank) answers."""
    examples: list[CalibrationExample]

    @property
    def needed(self) -> bool:
        """With too few written answers, the exercise gets no examples."""
        return self.answers >= MIN_ANSWERS

    @property
    def ready(self) -> bool:
        return not self.needed or (
            len(self.examples) >= MIN_EXAMPLES
            and all(is_graded(e, self.exercise) for e in self.examples)
        )


def _examples(session: Session, exam: Exam) -> list[CalibrationExample]:
    ids: list[int] = [e.id for form in exam.forms for e in form.exercises]
    return list(
        session.scalars(
            select(CalibrationExample)
            .where(CalibrationExample.exercise_id.in_(ids))
            .order_by(CalibrationExample.id)
        )
    )


def overview(
    session: Session, exam: Exam, answers: Sequence[Answer] | None = None
) -> list[ExerciseCalibration]:
    """Each exercise of the exam, in the forms' order, with its examples."""
    found: Sequence[Answer] = answers_of_exam(session, exam) if answers is None else answers
    examples: list[CalibrationExample] = _examples(session, exam)
    return [
        ExerciseCalibration(
            exercise=exercise,
            answers=len(_candidates(found, exercise.id)),
            examples=[
                e for e in examples if e.exercise_id == exercise.id and not e.answer_sheet.is_blank
            ],
        )
        for form in exam.forms_in_use
        for exercise in form.exercises
    ]


def example_sheets(session: Session, exam: Exam) -> dict[int, CalibrationExample]:
    """The examples by answer sheet; none while the setting is off (then they are ordinary
    answers, graded by the AI)."""
    if not is_on(exam):
        return {}
    return {e.answer_sheet_id: e for e in _examples(session, exam)}


def not_ready(session: Session, exam: Exam) -> list[int]:
    """The exercises whose examples aren't all chosen and graded yet; none with it off."""
    if not is_on(exam):
        return []
    return [
        c.exercise.id
        for c in overview(session, exam)
        if not c.ready and not c.exercise.form.released
    ]


def fingerprint(exercise: Exercise) -> str | None:
    """What the grading calls of the exercise get from its examples; None without any. Part of
    each answer's input version: a change makes the exercise's grades out of date."""
    examples: list[CalibrationExample] = sent_examples(exercise)
    if not examples:
        return None
    content: list[object] = [
        [e.answer_sheet_id, e.rubric_version_id, e.breakdown, e.comment]
        for e in sorted(examples, key=lambda e: e.answer_sheet_id)
    ]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()[:12]


# ---- Changes --------------------------------------------------------------------------------


def _check_changeable(session: Session, exam: Exam) -> None:
    """While the exam is being graded, with the setting on, and no run on its way."""
    check_course_active(session, exam)
    check_pseudonymized(exam)
    if exam.status != ExamStatus.GRADING:
        raise ConflictError(
            code="exam_not_grading",
            message=f"Exam {exam.exam_code} is in {exam.status}: its examples are fixed",
            ids=[exam.id],
        )
    if not is_on(exam):
        raise ConflictError(
            code="calibration_off",
            message=f"Calibration examples are off for exam {exam.exam_code}",
            ids=[exam.id],
        )
    running: list[int] = [job.id for job in unfinished_jobs(session, exam.id, GRADE_JOB)]
    if running:
        raise ConflictError(
            code="grading_running",
            message="A grading run of this exam is on its way: wait for it or cancel it first",
            ids=running,
        )


def _candidates(answers: Sequence[Answer], exercise_id: int) -> list[Candidate]:
    return [
        Candidate(sheet_id=a.sheet.id, ink=a.sheet.ink or 0.0)
        for a in answers
        if a.sheet.exercise_id == exercise_id
        and not a.sheet.is_blank
        and all(part.page is not None for part in a.parts)  # a missing page can't be shown
    ]


def suggest_missing(session: Session, data_dir: DataDir, exam_id: int) -> Exam:
    """Suggests examples for every exercise that needs them and has fewer than it needs: none
    yet, or one turned out blank (its place goes to another answer). Measures the answers' ink
    first (how much is written). Commits."""
    exam: Exam = get_exam(session, exam_id)
    _check_changeable(session, exam)
    blanks.measure(session, data_dir, answers_of_exam(session, exam))
    exam = get_exam(session, exam_id)
    answers: list[Answer] = answers_of_exam(session, exam)
    for found in overview(session, exam, answers):
        if len(found.examples) >= MIN_EXAMPLES or not found.needed or found.exercise.form.released:
            continue
        for example in found.exercise.calibration_examples:
            if example.answer_sheet.is_blank:
                session.delete(example)
        taken: set[int] = {e.answer_sheet_id for e in found.examples}
        fresh: list[int] = [
            s for s in suggest(_candidates(answers, found.exercise.id)) if s not in taken
        ]
        for sheet_id in fresh[: SUGGESTED - len(taken)]:
            session.add(
                instance=CalibrationExample(exercise_id=found.exercise.id, answer_sheet_id=sheet_id)
            )
    session.commit()
    return exam


def _example(session: Session, example_id: int) -> tuple[CalibrationExample, Exam]:
    example: CalibrationExample | None = session.get(entity=CalibrationExample, ident=example_id)
    if example is None:
        raise NotFoundError(what="calibration_example", id=example_id)
    exam: Exam = get_exam(session, example.exercise.form.exam_id)
    _check_changeable(session, exam)
    check_form_open(example.exercise.form)
    return example, exam


def swap(session: Session, example_id: int) -> CalibrationExample:
    """Another answer instead (the next of about the same length); its points go. 409
    `no_other_answer` if every written answer is an example already. Commits."""
    example, exam = _example(session, example_id)
    answers: list[Answer] = answers_of_exam(session, exam)
    taken: list[int] = [e.answer_sheet_id for e in _examples(session, exam)]
    other: int | None = replacement(
        _candidates(answers, example.exercise_id), taken, example.answer_sheet_id
    )
    if other is None:
        raise ConflictError(
            code="no_other_answer",
            message="Every written answer of this exercise is an example already",
            ids=[example.exercise_id],
        )
    session.delete(example)
    session.flush()  # the old answer sheet is free before the new example takes its place
    new = CalibrationExample(exercise_id=example.exercise_id, answer_sheet_id=other)
    session.add(instance=new)
    session.flush()
    audit.record(
        session, entity=new, action="swapped", payload={"from_sheet": example.answer_sheet_id}
    )
    session.commit()
    return new


def remove(session: Session, example_id: int) -> None:
    """409 `too_few_examples` below 2. Commits."""
    example, exam = _example(session, example_id)
    if sum(e.exercise_id == example.exercise_id for e in _examples(session, exam)) <= MIN_EXAMPLES:
        raise ConflictError(
            code="too_few_examples",
            message=f"An exercise keeps at least {MIN_EXAMPLES} calibration examples",
            ids=[example.exercise_id],
        )
    audit.record(session, entity=example, action="deleted")
    session.delete(example)
    session.commit()


def grade(
    session: Session, example_id: int, points: dict[str, Decimal], comment: str
) -> CalibrationExample:
    """The teacher's points per criterion (of the confirmed rubric) and an optional comment.
    409 `points_invalid` with what doesn't fit the rubric, `note_names_student` (the comment
    goes to the AI). Commits."""
    example, exam = _example(session, example_id)
    check_no_names(session, exam, comment)
    exercise: Exercise = example.exercise
    version: RubricVersion | None = exercise.confirmed_rubric
    if version is None:
        raise ConflictError(
            code="not_ready",
            message=f"Exercise {exercise.label} has no confirmed rubric",
            ids=[exercise.id],
        )
    rubric: Rubric = Rubric.model_validate(obj=version.rubric)
    problems: list[str] = points_problems(rubric, exercise.point_step, points)
    if problems:
        raise ConflictError(code="points_invalid", message="; ".join(problems), ids=[example.id])
    example.rubric_version_id = version.id
    example.breakdown = [
        {"criterion_id": c.id, "points": float(points[c.id])} for c in rubric.criteria
    ]
    example.comment = comment.strip()
    audit.record(
        session,
        entity=example,
        action="graded",
        payload={"points": float(points_of(example)), "comment": example.comment},
    )
    session.commit()
    return example
