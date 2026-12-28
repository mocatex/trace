"""The AI's grades of an evaluation exam next to the teacher's own points (M9 step 2, spec
§4.11): which answers can be compared, and the metrics per exercise, overall and per student
(domain/evaluation.py).

An answer is compared when its copy has a student, the teacher gave that student points for
the exercise, and the AI's latest result is current (graded, or blank: 0 points). The others
are counted by why not: the AI has no current result (not graded yet, failed, stale, or no copy
of that student at all), or the teacher gave no points.
"""

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exam, Exercise
from trace_app.domain.evaluation import (
    Metrics,
    Pair,
    StudentMarks,
    mark_metrics,
    metrics,
    student_marks,
)
from trace_app.domain.exam_settings import GradeScaleSettings
from trace_app.domain.marks import GradeScale, SwissScale
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.grading_results import AnswerResult, answer_results
from trace_app.services.reference_points import evaluation_exam, get_points

type Unmatched = Literal["ai_missing", "teacher_missing"]
"""Why an answer isn't compared: the AI has no current result for it (or the student has no
copy), or the teacher gave no points for it."""


@dataclass(frozen=True)
class ExerciseEvaluation:
    exercise: Exercise
    metrics: Metrics
    unmatched: Counter[Unmatched] = field(default_factory=Counter)


@dataclass(frozen=True)
class Compared:
    """One answer with both: the AI's current result and the teacher's points."""

    result: AnswerResult
    pair: Pair


@dataclass(frozen=True)
class Evaluation:
    overall: Metrics
    """Every compared answer of the exam."""
    exercises: list[ExerciseEvaluation]
    """Form by form, in their order."""
    students: list[StudentMarks]
    """Students with a compared answer for every exercise of their variant."""
    marks: Metrics
    """The mark differences of `students`: within one step means within half a mark."""
    incomplete_students: int
    """Students with points from the teacher whose marks can't be compared (an exercise
    without points or without a current AI result)."""
    compared: list[Compared]
    """Every compared answer, by copy number and then in the exam's exercise order."""


def evaluate(session: Session, exam_id: int) -> Evaluation:
    exam: Exam = evaluation_exam(session, exam_id)
    teacher: dict[tuple[int, int], Decimal] = {
        (p.student_id, p.exercise_id): p.points for p in get_points(session, exam_id)
    }
    exercises: dict[int, Exercise] = {e.id: e for f in exam.forms for e in f.exercises}
    order: dict[int, int] = {exercise_id: n for n, exercise_id in enumerate(exercises)}
    results: list[AnswerResult] = answer_results(session, exam, answers_of_exam(session, exam))

    compared: list[Compared] = []
    unmatched: dict[int, Counter[Unmatched]] = {e: Counter() for e in exercises}
    exercises_of: dict[int, set[int]] = {}
    seen: set[tuple[int, int]] = set()
    for result in results:
        if result.student is None:
            continue
        exercise: Exercise = exercises[result.answer.sheet.exercise_id]
        key: tuple[int, int] = (result.student.id, exercise.id)
        seen.add(key)
        exercises_of.setdefault(result.student.id, set()).add(exercise.id)
        ai: Decimal | None = _current_points(result)
        given: Decimal | None = teacher.get(key)
        if given is not None and ai is not None:
            pair = Pair(
                student_id=key[0],
                exercise_id=exercise.id,
                teacher=given,
                ai=ai,
                point_step=exercise.point_step,
            )
            compared.append(Compared(result=result, pair=pair))
        elif given is not None:
            unmatched[exercise.id]["ai_missing"] += 1
        elif ai is not None:
            unmatched[exercise.id]["teacher_missing"] += 1
    for _student, exercise_id in teacher.keys() - seen:  # a student without a copy
        unmatched[exercise_id]["ai_missing"] += 1

    pairs: list[Pair] = [c.pair for c in compared]
    marks: list[StudentMarks] = student_marks(
        pairs,
        exercises_of={s: frozenset(e) for s, e in exercises_of.items()},
        scales={s: _scale(exam, exercises, e) for s, e in exercises_of.items()},
    )
    with_points: set[int] = {student_id for student_id, _ in teacher}
    return Evaluation(
        overall=metrics(pairs),
        exercises=[
            ExerciseEvaluation(
                exercise=exercise,
                metrics=metrics([p for p in pairs if p.exercise_id == exercise.id]),
                unmatched=unmatched[exercise.id],
            )
            for exercise in exercises.values()
        ],
        students=marks,
        marks=mark_metrics(marks),
        incomplete_students=len(with_points - {m.student_id for m in marks}),
        compared=sorted(compared, key=lambda c: (c.result.copy_number, order[c.pair.exercise_id])),
    )


def _current_points(result: AnswerResult) -> Decimal | None:
    """The AI's points if its latest result is current and has points (graded or blank)."""
    if result.state in ("graded", "blank") and result.grade is not None:
        return result.grade.points
    return None


def _scale(exam: Exam, exercises: dict[int, Exercise], of: set[int]) -> GradeScale:
    """The exam's scale for a student's variant: its points for the top mark, or the variant's
    total."""
    settings = GradeScaleSettings.model_validate(obj=exam.grade_scale)
    total: Decimal = sum((exercises[e].max_points for e in of), start=Decimal(0))
    return SwissScale(points_for_top_mark=settings.points_for_top_mark or total)
