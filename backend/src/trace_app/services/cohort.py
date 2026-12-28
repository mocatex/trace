"""The cohort pass (spec §4.5, pass 2): once every answer of an exercise has its pass-1 result,
one AI call sees them all side by side (as text: transcription and points per criterion, by
pseudonym) and returns observations for the teacher and consistency warnings. It never changes
points.

It runs in the grading run, after pass 1 (jobs/grade_answers.py), for each exercise that needs
one: the exam's "Cohort pass" setting is on, the exercise has at least `MIN_ANSWERS` answers
graded by the AI, and it has no current pass. A pass is current while the grades it saw are the
exercise's current results; after a re-grade the next run makes a new one, and the old one's
observations stay stored, out of date. A result that fails its checks is asked for once more;
if that fails too, the pass is stored as failed (no observations) and isn't redone until the
grades change.
"""

import logging
import time
from collections import Counter
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.cohort import CohortObservation, CohortPass
from trace_app.db.models.exam import Exam, Exercise, RubricVersion
from trace_app.db.models.grading import AIGrade
from trace_app.domain.cohort import MIN_ANSWERS, CheckedCohort, Finding, check_cohort
from trace_app.domain.exam_settings import ExamSettings
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.rubric import Rubric
from trace_app.jobs.handler import UsageLimitReachedError
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GraderError,
    GraderUnavailableError,
    UsageLimitError,
)
from trace_app.llm.cohort_prompt import CriterionPoints, GradedAnswer, cohort_request
from trace_app.llm.prompting import ExerciseForGrading
from trace_app.services.answer_sheets import Answer, answers_of_exam
from trace_app.services.exams import check_pseudonymized, get_exam, set_status
from trace_app.services.grading import (
    confirmed_rubrics,
    exercise_for_grading,
    is_current,
    latest_grades,
    to_grade,
)
from trace_app.services.llm_calls import store_call
from trace_app.storage.data_dir import DataDir

logger: logging.Logger = logging.getLogger(name=__name__)

type CohortState = Literal["off", "waiting", "too_few", "to_do", "done", "failed"]
"""An exercise's cohort pass: the exam's setting is off; its answers aren't all graded yet;
fewer than `MIN_ANSWERS` answers (or graded by the AI); to do; done (current); failed (current,
no result)."""

OPEN: tuple[CohortState, ...] = ("waiting", "to_do")
"""States a grading run still has work for."""


@dataclass(frozen=True)
class ExerciseCohort:
    exercise_id: int
    state: CohortState
    latest: CohortPass | None
    """The exercise's newest pass: current if `state` is done or failed, else out of date."""
    grades: list[AIGrade]
    """The current results of its answers, in the exam's copy order (empty while waiting)."""


def states(session: Session, exam: Exam) -> dict[int, ExerciseCohort]:
    """Every exercise of the exam, by id."""
    settings: ExamSettings = ExamSettings.model_validate(obj=exam.settings)
    current, counts = _current_grades(session, exam)
    latest: dict[int, CohortPass] = {
        found.exercise_id: found
        for found in session.scalars(
            select(CohortPass).where(CohortPass.exercise_id.in_(current)).order_by(CohortPass.id)
        )
    }
    found: dict[int, ExerciseCohort] = {}
    for exercise_id, grades in current.items():
        newest: CohortPass | None = latest.get(exercise_id)
        state: CohortState = _state(settings.cohort_pass, counts[exercise_id], grades, newest)
        found[exercise_id] = ExerciseCohort(
            exercise_id=exercise_id, state=state, latest=newest, grades=grades or []
        )
    return found


def _state(
    on: bool, answers: int, grades: list[AIGrade] | None, newest: CohortPass | None
) -> CohortState:
    if not on:
        return "off"
    if answers < MIN_ANSWERS:  # never enough, whatever pass 1 gives
        return "too_few"
    if grades is None:
        return "waiting"
    if sum(grade.outcome == "graded" for grade in grades) < MIN_ANSWERS:
        return "too_few"
    if newest is not None and set(newest.grade_ids) == {grade.id for grade in grades}:
        return "done" if newest.outcome == "done" else "failed"
    return "to_do"


def _current_grades(
    session: Session, exam: Exam
) -> tuple[dict[int, list[AIGrade] | None], Counter[int]]:
    """Each exercise's current results, by copy (None while one of its answers has none), and
    how many answers each has."""
    answers: list[Answer] = answers_of_exam(session, exam)
    latest: dict[int, AIGrade] = latest_grades(session, [a.sheet.id for a in answers])
    rubric_ids: dict[int, int | None] = confirmed_rubrics(exam)
    found: dict[int, list[AIGrade] | None] = {e: [] for e in rubric_ids}
    counts: Counter[int] = Counter(answer.sheet.exercise_id for answer in answers)
    for answer in answers:
        exercise_id: int = answer.sheet.exercise_id
        grades: list[AIGrade] | None = found.get(exercise_id)
        grade: AIGrade | None = latest.get(answer.sheet.id)
        if grades is None:
            continue
        if grade is not None and is_current(grade, answer, rubric_ids):
            grades.append(grade)
        else:
            found[exercise_id] = None
    return found, counts


def to_run(session: Session, exam: Exam) -> list[int]:
    """The exercises a grading run makes a cohort pass for, once pass 1 is done: those that
    need one now, and those still waiting for their answers' results (the run grades them
    first; with too few graded by the AI then, nothing is sent)."""
    return [e.exercise_id for e in states(session, exam).values() if e.state in OPEN]


def finish_run(session: Session, exam_id: int) -> None:
    """After a grading run: once every answer has a current result and every cohort pass is
    done (or isn't needed), the exam moves on to the review. Commits."""
    exam: Exam = get_exam(session, exam_id)
    if exam.status != ExamStatus.GRADING or to_grade(session, exam) or to_run(session, exam):
        return
    set_status(session, exam, new=ExamStatus.REVIEW)


# ---- One exercise's pass ---------------------------------------------------------------------


@dataclass(frozen=True)
class _Task:
    """Everything the call needs, gathered before it (no session stays open meanwhile)."""

    exam_id: int
    exercise_id: int
    rubric_version_id: int
    grade_ids: list[int]
    exercise: ExerciseForGrading
    answers: list[GradedAnswer]


def run_exercise(
    sessions: sessionmaker[Session], data_dir: DataDir, grader: GraderBackend, exercise_id: int
) -> None:
    """The exercise's cohort pass, unless it doesn't need one (any more). 409
    `not_pseudonymized` if the exam isn't confirmed. UsageLimitReachedError: the run pauses
    and this pass stays to do. GraderUnavailableError: the run fails."""
    with sessions() as session:
        task: _Task | None = _prepare(session, data_dir, exercise_id)
    if task is None:
        return
    findings, call_id = _ask(sessions, grader, task)
    with sessions() as session:
        session.add(
            instance=CohortPass(
                exercise_id=task.exercise_id,
                llm_call_id=call_id,
                grade_ids=task.grade_ids,
                outcome="failed" if findings is None else "done",
                observations=[
                    CohortObservation(
                        type=f.type, description=f.description, pseudonyms=list(f.pseudonyms)
                    )
                    for f in findings or []
                ],
            )
        )
        try:
            session.commit()
        except IntegrityError:  # the exercise went with its exam meanwhile
            session.rollback()
            logger.info("Exercise %d is gone: its cohort pass isn't stored", exercise_id)


def _prepare(session: Session, data_dir: DataDir, exercise_id: int) -> _Task | None:
    exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
    if exercise is None:
        return None
    exam: Exam = get_exam(session, exercise.form.exam_id)
    check_pseudonymized(exam)
    found: ExerciseCohort | None = states(session, exam).get(exercise_id)
    rubric_version: RubricVersion | None = exercise.confirmed_rubric
    if found is None or found.state != "to_do" or rubric_version is None:
        return None
    rubric: Rubric = Rubric.model_validate(obj=rubric_version.rubric)
    maxima = {criterion.id: criterion.max_points for criterion in rubric.criteria}
    answers: list[GradedAnswer] = [
        GradedAnswer(
            pseudonym=grade.answer_sheet.pseudonym,
            transcription=grade.transcription,
            points=grade.points,
            breakdown=[
                CriterionPoints(
                    criterion_id=str(item["criterion_id"]),
                    points=_decimal(item.get("points")),
                    max_points=maxima.get(str(item["criterion_id"]), _decimal(0)),
                    comment=str(item.get("comment") or ""),
                )
                for item in grade.breakdown
            ],
        )
        for grade in found.grades
        if grade.outcome == "graded" and grade.points is not None
    ]
    return _Task(
        exam_id=exam.id,
        exercise_id=exercise.id,
        rubric_version_id=rubric_version.id,
        grade_ids=[grade.id for grade in found.grades],
        exercise=exercise_for_grading(data_dir, exam, exercise, rubric),
        answers=answers,
    )


def _decimal(value: object) -> Decimal:
    return Decimal(str(value)) if isinstance(value, int | float | str) else Decimal(0)


def _ask(
    sessions: sessionmaker[Session], grader: GraderBackend, task: _Task
) -> tuple[list[Finding] | None, int | None]:
    """The checked findings and the last call's id; once more if the first try fails (with
    its problems, if it had a result). None if neither try gave a usable result. Every call
    is stored as it returns."""
    pseudonyms: list[str] = [answer.pseudonym for answer in task.answers]
    request: AiRequest = cohort_request(task.exercise, task.answers)
    last_call: int | None = None
    for attempt in (1, 2):
        started: float = time.monotonic()
        try:
            reply: GradeReply = grader.ask(request)
        except UsageLimitError as error:
            raise UsageLimitReachedError(resume_after=error.resume_after) from error
        except GraderUnavailableError:
            raise
        except GraderError as error:
            trouble: str = str(error) or type(error).__name__
            last_call = _store(
                sessions, grader, task, request, started, pseudonyms, error=trouble, raw=error.raw
            )
            request = replace(request, attempt=attempt + 1)
            continue
        checked: CheckedCohort = check_cohort(reply.output, pseudonyms)
        problems: str | None = "; ".join(checked.problems) or None
        last_call = _store(
            sessions, grader, task, request, started, pseudonyms, reply=reply, problems=problems
        )
        if checked.findings is not None:
            return checked.findings, last_call
        request = cohort_request(task.exercise, task.answers, checked.problems)
    return None, last_call


def _store(
    sessions: sessionmaker[Session],
    grader: GraderBackend,
    task: _Task,
    request: AiRequest,
    started: float,
    pseudonyms: list[str],
    reply: GradeReply | None = None,
    problems: str | None = None,
    error: str | None = None,
    raw: str | None = None,
) -> int:
    return store_call(
        sessions,
        grader,
        task.exam_id,
        request,
        started,
        reply=reply,
        problems=problems,
        error=error,
        raw=raw,
        exercise_id=task.exercise_id,
        rubric_version_id=task.rubric_version_id,
        pseudonyms=pseudonyms,
    )
