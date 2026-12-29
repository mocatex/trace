"""What a grading run found, on the Grading step: per exercise, every answer of an exercise with
its points, and one answer in full (transcription, points per criterion, feedback, flags and the
AI calls behind it), and the teacher's own points where they entered some (services/review.py).
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.calibration import CalibrationExample
from trace_app.db.models.exam import Exam, Exercise, RubricVersion
from trace_app.db.models.grading import AIGrade, LLMCall
from trace_app.db.models.review import HumanGrade
from trace_app.db.models.school_class import Student
from trace_app.domain.rubric import Rubric
from trace_app.services import calibration
from trace_app.services.answer_sheets import Answer, answer_of, answers_of_exam
from trace_app.services.errors import NotFoundError
from trace_app.services.exams import get_exam
from trace_app.services.grading import confirmed_rubrics, is_current, latest_grades, own_grades
from trace_app.services.scans import copies_in_strip_order

AnswerState = Literal["graded", "blank", "failed", "stale", "open"]
"""An answer's latest result: by the AI, blank (0 points, not sent), failed (graded by hand
in the review), stale (made on an older rubric or picture; graded again by the next run), none
yet."""

_OUTCOME_STATES: Final[dict[str, AnswerState]] = {
    "graded": "graded",
    "blank": "blank",
    "failed": "failed",
}


@dataclass(frozen=True)
class AnswerResult:
    answer: Answer
    copy_number: int
    """"Copy 7", as on the Scans and Students steps."""
    student: Student | None
    state: AnswerState
    grade: AIGrade | None
    """The latest grade, also when stale."""
    example: CalibrationExample | None = None
    """A calibration example: the teacher graded it too, as a hint for the AI. The AI's
    result still counts."""
    own: HumanGrade | None = None
    """The teacher's own points, from the review or after a veto: they count instead of the
    AI's."""

    @property
    def points(self) -> Decimal | None:
        """The answer's result: the teacher's own points, else the AI's (None without)."""
        if self.own is not None:
            return self.own.points
        return self.grade.points if self.grade is not None else None

    @property
    def counting_points(self) -> Decimal | None:
        """The points that count now: never an AI grade that is out of date."""
        return self.points if self.own is not None or self.state in ("graded", "blank") else None


@dataclass(frozen=True)
class ExerciseResult:
    exercise: Exercise
    states: Counter[AnswerState]
    flagged: int
    """Graded by the AI, with a flag."""
    by_hand: int
    """No usable result from the AI, and no points of the teacher yet."""
    mean: Decimal | None
    """Average points of the answers with a current result or the teacher's own points (blank
    ones count as 0), rounded to two places; None while there are none."""


def exercise_results(session: Session, exam_id: int) -> list[ExerciseResult]:
    """Every exercise of the exam, form by form, in their order; not of a late variant still in
    preparation."""
    exam: Exam = get_exam(session, exam_id)
    answers: dict[int, list[AnswerResult]] = answers_by_exercise(session, exam)
    return [
        _summary(exercise, answers[exercise.id])
        for form in exam.forms_in_use
        for exercise in form.exercises
    ]


def answers_by_exercise(
    session: Session, exam: Exam, *, vetoes: bool = True
) -> dict[int, list[AnswerResult]]:
    """Every exercise's answers by copy number; an exercise without answers has none. `vetoes`
    as in `answer_results`."""
    found: dict[int, list[AnswerResult]] = {e.id: [] for f in exam.forms for e in f.exercises}
    for result in answer_results(session, exam, answers_of_exam(session, exam), vetoes=vetoes):
        found[result.answer.sheet.exercise_id].append(result)
    return {e: sorted(results, key=lambda r: r.copy_number) for e, results in found.items()}


def answers_of_exercise(session: Session, exercise_id: int) -> tuple[Exercise, list[AnswerResult]]:
    """Every copy's answer to the exercise, by copy number."""
    exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
    if exercise is None:
        raise NotFoundError(what="exercise", id=exercise_id)
    exam: Exam = get_exam(session, exercise.form.exam_id)
    answers: list[Answer] = [
        a for a in answers_of_exam(session, exam) if a.sheet.exercise_id == exercise_id
    ]
    results: list[AnswerResult] = answer_results(session, exam, answers)
    return exercise, sorted(results, key=lambda r: r.copy_number)


@dataclass(frozen=True)
class AnswerDetail:
    result: AnswerResult
    exercise: Exercise
    rubric: Rubric | None
    """The rubric the grade was made with (its criteria name the breakdown's ids)."""
    rubric_version: int | None
    own_rubric: Rubric | None
    """The rubric the teacher's own points were given on; None without own points."""
    calls: list[LLMCall]
    """Every request about this answer, newest first."""


def answer_detail(session: Session, sheet_id: int) -> AnswerDetail:
    answer: Answer = answer_of(session, sheet_id)
    sheet: AnswerSheet = answer.sheet
    exercise: Exercise = session.get_one(entity=Exercise, ident=sheet.exercise_id)
    exam: Exam = get_exam(session, exercise.form.exam_id)
    [result] = answer_results(session, exam, [answer])
    version_id: int | None = (
        result.grade.rubric_version_id
        if result.grade is not None
        else result.example.rubric_version_id
        if result.example is not None
        else None
    )
    version: RubricVersion | None = (
        session.get(entity=RubricVersion, ident=version_id) if version_id is not None else None
    )
    calls: Sequence[LLMCall] = session.scalars(
        select(LLMCall)
        .where(LLMCall.exercise_id == exercise.id, LLMCall.purpose == "grade")
        .order_by(LLMCall.id.desc())
    ).all()
    return AnswerDetail(
        result=result,
        exercise=exercise,
        rubric=Rubric.model_validate(obj=version.rubric) if version is not None else None,
        rubric_version=version.version if version is not None else None,
        own_rubric=None
        if result.own is None
        else Rubric.model_validate(
            obj=session.get_one(entity=RubricVersion, ident=result.own.rubric_version_id).rubric
        ),
        calls=[call for call in calls if sheet.pseudonym in call.pseudonyms],
    )


def answer_results(
    session: Session, exam: Exam, answers: list[Answer], *, vetoes: bool = True
) -> list[AnswerResult]:
    """Each answer with its latest result and its state, its copy number and student. Without
    `vetoes`: as in the first report, whatever was graded again since."""
    latest: dict[int, AIGrade] = latest_grades(session, [a.sheet.id for a in answers])
    rubrics: dict[int, int | None] = confirmed_rubrics(exam)
    copies = copies_in_strip_order(session, exam)
    numbers: dict[int, int] = {copy.id: number for number, copy in enumerate(copies, start=1)}
    student_ids: dict[int, int | None] = {copy.id: copy.student_id for copy in copies}
    students: dict[int, Student] = {
        student.id: student
        for student in session.scalars(
            select(Student).where(
                Student.id.in_({s for s in student_ids.values() if s is not None})
            )
        )
    }
    examples: dict[int, CalibrationExample] = calibration.example_sheets(session, exam)
    own: dict[int, HumanGrade] = own_grades(session, [a.sheet.id for a in answers], vetoes=vetoes)
    results: list[AnswerResult] = []
    for answer in answers:
        grade: AIGrade | None = latest.get(answer.sheet.id)
        example: CalibrationExample | None = examples.get(answer.sheet.id)
        state: AnswerState
        if grade is None:
            state = "open"
        elif not is_current(grade, answer, rubrics):
            state = "stale"
        else:
            state = _OUTCOME_STATES[grade.outcome]
        copy_id: int = answer.sheet.submission_id
        student_id: int | None = student_ids.get(copy_id)
        results.append(
            AnswerResult(
                answer=answer,
                copy_number=numbers.get(copy_id, 0),
                student=students.get(student_id) if student_id is not None else None,
                state=state,
                grade=grade,
                example=example,
                own=own.get(answer.sheet.id),
            )
        )
    return results


def _summary(exercise: Exercise, results: list[AnswerResult]) -> ExerciseResult:
    states: Counter[AnswerState] = Counter(r.state for r in results)
    scored: list[Decimal] = [p for r in results if (p := r.counting_points) is not None]
    return ExerciseResult(
        exercise=exercise,
        states=states,
        flagged=sum(
            r.state == "graded" and r.grade is not None and bool(r.grade.flags) for r in results
        ),
        by_hand=sum(r.state == "failed" and r.own is None for r in results),
        mean=round(sum(scored, start=Decimal(0)) / len(scored), 2) if scored else None,
    )
