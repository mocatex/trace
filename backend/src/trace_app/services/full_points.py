"""Giving full points to several answers at once, without the AI (spec §4.6, M11 step 3c): what the
teacher does about an observation like "the question can be read in two ways".

On the whole exercise or some of its criteria, for everyone or some answers. The points are the
teacher's own (HumanGrade), so they count whatever the AI says later, and nobody loses any. Full
points on the whole exercise settle an answer; on some criteria, the rest of it is still to be
checked, so an answer of the review set stays open there (services/review.py, `checked_own`).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy.orm import Session

from trace_app.db.models.cohort import CohortObservation
from trace_app.db.models.exam import Exam, RubricVersion
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.review import HumanGrade, ReviewItem
from trace_app.domain.json import JSONObject
from trace_app.domain.review import OverrideReason, ReviewReason
from trace_app.domain.rubric import Rubric
from trace_app.services import audit, cohort
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import get_exam
from trace_app.services.grading import own_grades
from trace_app.services.grading_results import AnswerResult, answers_of_exercise
from trace_app.services.review import (
    approved_grades,
    check_in_review,
    checked_own,
    review_set_of,
)


@dataclass(frozen=True)
class FullPoints:
    """What the teacher gives, and to whom."""

    criteria: Sequence[str]
    """By id, of the confirmed rubric."""
    sheet_ids: Sequence[int] | None
    """None: every answer to the exercise."""
    blank: bool
    """Blank answers get the points too."""
    comment: str
    """For the students: replaces the comment on these criteria (empty: there's none then)."""
    observation_id: int | None
    """The AI's observation it's about: kept with the points as the teacher's note."""


def give(session: Session, exercise_id: int, given: FullPoints) -> list[HumanGrade]:
    """New own points for every answer that gains some; the others stay as they are. Without
    the AI's points, an answer only gets full points on the whole exercise.

    409 `criterion_unknown`, `grade_out_of_date` (some have to be graded again first),
    `nobody_gains`, and those of `check_in_review`. Commits."""
    exercise, results = answers_of_exercise(session, exercise_id)
    exam: Exam = get_exam(session, exercise.form.exam_id)
    check_in_review(session, exam)
    version: RubricVersion | None = exercise.confirmed_rubric
    assert version is not None  # a graded exercise has one, and it's never deleted
    rubric: Rubric = Rubric.model_validate(obj=version.rubric)
    chosen: set[str] = set(given.criteria)
    if not chosen or chosen - {c.id for c in rubric.criteria}:
        raise ConflictError(
            code="criterion_unknown",
            message="Choose criteria of the exercise's rubric",
            ids=[exercise_id],
        )
    whole: bool = len(chosen) == len(rubric.criteria)
    asked: list[AnswerResult] = [
        r for r in _asked(results, given.sheet_ids) if given.blank or not _is_blank(r)
    ]
    if stale := [
        r.answer.sheet.id for r in asked if r.own is None and r.state in ("stale", "open")
    ]:
        raise ConflictError(
            code="grade_out_of_date",
            message="These answers have to be graded again first",
            ids=stale,
        )
    observation: CohortObservation | None = _observation(session, exam, given.observation_id)
    in_set: dict[int, ReviewReason] = review_set_of(session, exam.id)
    checked: set[int] = _checked(session, asked)
    new: list[HumanGrade] = []
    for result in asked:
        grade: AIGrade | None = result.grade
        breakdown: list[JSONObject] | None = _raised(rubric, chosen, result, given.comment)
        if grade is None or breakdown is None:
            continue
        points: Decimal = sum((_points(item) for item in breakdown), start=Decimal(0))
        changed: bool = grade.outcome == "graded" and points != grade.points
        own = HumanGrade(
            answer_sheet=result.answer.sheet,
            ai_grade_id=grade.id,
            rubric_version_id=version.id,
            kind="review_override",
            points=points,
            breakdown=breakdown,
            feedback=result.own.feedback if result.own is not None else grade.feedback,
            reason=_reason(observation) if changed else None,
            note=observation.description if observation is not None else "",
        )
        session.add(instance=own)
        session.flush()  # gives it its id
        if whole or result.answer.sheet.id in checked:
            session.add(
                instance=ReviewItem(
                    answer_sheet_id=result.answer.sheet.id,
                    ai_grade_id=grade.id,
                    human_grade_id=own.id,
                    reason=in_set.get(result.answer.sheet.id),
                    outcome="overridden",
                )
            )
        audit.record(
            session,
            entity=own,
            action="created",
            payload={
                "points": float(points),
                "ai_points": float(grade.points) if grade.points is not None else None,
                "reason": own.reason,
                "full_points_on": [c.id for c in rubric.criteria if c.id in chosen],
            },
        )
        new.append(own)
    if not new:
        raise ConflictError(
            code="nobody_gains",
            message="All of these answers have full points there already",
            ids=[exercise_id],
        )
    session.commit()
    return new


def take_back(session: Session, exam_id: int, own_ids: Sequence[int]) -> None:
    """Takes own points back (a slip with many answers at once): what the answers had before
    counts again. All or none: 404 if they aren't the exam's, 409 `points_replaced` if an answer
    got other points since, and those of `check_in_review`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    check_in_review(session, exam)
    sheet_ids: list[int] = [a.sheet.id for a in answers_of_exam(session, exam)]
    latest: dict[int, HumanGrade] = {g.id: g for g in own_grades(session, sheet_ids).values()}
    for own_id in own_ids:
        if own_id not in latest:
            found: HumanGrade | None = session.get(entity=HumanGrade, ident=own_id)
            if found is None or found.answer_sheet_id not in sheet_ids:
                raise NotFoundError("human_grade", own_id)
            raise ConflictError(
                code="points_replaced",
                message="An answer has other points since",
                ids=[found.answer_sheet_id],
            )
    for own_id in dict.fromkeys(own_ids):
        audit.record(
            session,
            entity=latest[own_id],
            action="taken_back",
            payload={"points": float(latest[own_id].points)},
        )
        session.delete(instance=latest[own_id])  # its review item goes with it
    session.commit()


def _asked(results: list[AnswerResult], sheet_ids: Sequence[int] | None) -> list[AnswerResult]:
    if sheet_ids is None:
        return results
    by_id: dict[int, AnswerResult] = {r.answer.sheet.id: r for r in results}
    for sheet_id in sheet_ids:
        if sheet_id not in by_id:
            raise NotFoundError("answer_sheet", sheet_id)
    return [by_id[sheet_id] for sheet_id in dict.fromkeys(sheet_ids)]


def _is_blank(result: AnswerResult) -> bool:
    return result.state == "blank" and result.own is None


def _observation(
    session: Session, exam: Exam, observation_id: int | None
) -> CohortObservation | None:
    """Of one of the exam's current cohort passes; an older one doesn't matter any more."""
    return next(
        (
            observation
            for found in cohort.states(session, exam).values()
            for observation in cohort.current_observations(found)
            if observation.id == observation_id
        ),
        None,
    )


def _reason(observation: CohortObservation | None) -> OverrideReason:
    """Why the AI's points change, for the statistics: alike answers got fewer points here, or
    the task or rubric didn't say it clearly enough."""
    if observation is not None and observation.type == "consistency":
        return "too_strict"
    return "rubric_unclear"


def _checked(session: Session, results: list[AnswerResult]) -> set[int]:
    """The answers (by sheet id) the teacher has checked before: they stay checked."""
    own: set[int] = checked_own(session, [r.own.id for r in results if r.own is not None])
    approved: set[int] = approved_grades(
        session, [r.grade.id for r in results if r.grade is not None and r.own is None]
    )
    return {
        r.answer.sheet.id
        for r in results
        if (r.own is not None and r.own.id in own)
        or (r.grade is not None and r.grade.id in approved)
    }


def _raised(
    rubric: Rubric, chosen: set[str], result: AnswerResult, comment: str
) -> list[JSONObject] | None:
    """The answer's points per criterion with full points on the chosen ones; None if it has them
    already, or if there are no points for the others."""
    before: dict[str, JSONObject] = {}
    if result.own is not None:
        before = {str(item["criterion_id"]): item for item in result.own.breakdown}
    elif result.grade is not None and result.grade.outcome != "failed":
        before = {str(item["criterion_id"]): item for item in result.grade.breakdown}
    if any(c.id not in before and c.id not in chosen for c in rubric.criteria):
        return None
    gains: set[str] = {
        c.id
        for c in rubric.criteria
        if c.id in chosen and (c.id not in before or _points(before[c.id]) < c.max_points)
    }
    if not gains:
        return None
    return [
        {"criterion_id": c.id, "points": float(c.max_points), "comment": comment}
        if c.id in gains
        else before[c.id]
        for c in rubric.criteria
    ]


def _points(item: JSONObject) -> Decimal:
    return Decimal(str(item.get("points", 0)))
