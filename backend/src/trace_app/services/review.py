"""The teacher's review of an exam (spec §4.6): which answers are in the review set, approving
AI grades, and the teacher's own points."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.cohort import CohortObservation
from trace_app.db.models.exam import Exam, Exercise, RubricVersion
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.review import HumanGrade, ReviewItem
from trace_app.domain.exam_settings import ExamSettings
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.grading import points_problems
from trace_app.domain.json import JSONValue
from trace_app.domain.review import (
    AnswerToReview,
    OverrideReason,
    ReviewReason,
    ReviewState,
    review_set,
)
from trace_app.domain.rubric import Rubric
from trace_app.services import audit, cohort
from trace_app.services.answer_sheets import Answer, answers_of_exam
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_course_active, get_exam
from trace_app.services.grading import confirmed_rubrics, is_current, latest_grades, own_grades
from trace_app.services.released import check_copies_open, check_form_open


def review_set_of(session: Session, exam_id: int) -> dict[int, ReviewReason]:
    """The answers of the exam the teacher must check (by sheet id, by copy and exercise), and
    why.

    An answer whose grade is out of date keeps its place by that grade until it's graded again,
    so the sample doesn't move meanwhile; one never graded isn't in it yet. Consistency
    warnings count while their cohort pass is current. A variant with fewer answers per exercise
    than a cohort pass needs is in it as a whole, and so is a late copy once the others' reports
    are out: it isn't compared with them any more."""
    exam: Exam = get_exam(session, exam_id)
    answers = answers_of_exam(session, exam)
    latest = latest_grades(session, [a.sheet.id for a in answers])
    warned: set[str] = {
        pseudonym
        for found in cohort.states(session, exam).values()
        for pseudonym in cohort.current_warnings(found)
    }
    counts: Counter[int] = Counter(answer.sheet.exercise_id for answer in answers)
    # What the class wrote together counts as one, also once a late variant made it "A".
    together: bool = sum(not form.added_late for form in exam.forms) == 1
    few: set[int] = {
        exercise.id
        for form in exam.forms
        if form.added_late or not together
        for exercise in form.exercises
        if counts[exercise.id] < cohort.MIN_ANSWERS
    }
    return review_set(
        [
            AnswerToReview(
                sheet_id=answer.sheet.id,
                exercise_id=answer.sheet.exercise_id,
                flagged=bool(grade.flags) or grade.outcome != "graded",
                warned=answer.sheet.pseudonym in warned,
                few=answer.sheet.exercise_id in few or (exam.released and not answer.released),
            )
            for answer in answers
            if (grade := latest.get(answer.sheet.id)) is not None
        ],
        sample_percent=ExamSettings.model_validate(obj=exam.settings).review_sample_percent,
        seed=exam.review_seed,
    )


# ---- Decisions: approving a grade, or entering own points --------------------------------------


@dataclass(frozen=True)
class ReviewEntry:
    """An answer of the review set, or one the teacher decided on without being asked to."""

    sheet: AnswerSheet
    reason: ReviewReason | None
    """None: not in the review set."""
    state: ReviewState
    grade: AIGrade
    """The latest AI grade: the one to approve."""


def review_entries(session: Session, exam_id: int) -> list[ReviewEntry]:
    """The review set with what the teacher decided so far, by copy and exercise. Of released
    copies only the decisions: the random sample may fall on others now, but there's nothing to
    check any more."""
    asked: dict[int, ReviewReason] = review_set_of(session, exam_id)
    answers: list[Answer] = answers_of_exam(session, get_exam(session, exam_id))
    released: set[int] = {a.sheet.id for a in answers if a.released}
    sheets: list[AnswerSheet] = [a.sheet for a in answers]
    ids: list[int] = [sheet.id for sheet in sheets]
    latest: dict[int, AIGrade] = latest_grades(session, ids)
    own: dict[int, HumanGrade] = own_grades(session, ids)
    approved: set[int] = approved_grades(session, [grade.id for grade in latest.values()])
    checked: set[int] = checked_own(session, [grade.id for grade in own.values()])
    entries: list[ReviewEntry] = []
    for sheet in sheets:
        grade: AIGrade | None = latest.get(sheet.id)
        if grade is None:
            continue
        state: ReviewState = "open"
        if (given := own.get(sheet.id)) is not None:
            state = "overridden" if given.id in checked else "open"
        elif grade.id in approved:
            state = "approved"
        reason: ReviewReason | None = asked.get(sheet.id)
        if state != "open" or (reason is not None and sheet.id not in released):
            entries.append(ReviewEntry(sheet, reason, state, grade))
    return entries


def approve(session: Session, exam_id: int, grade_ids: Sequence[int]) -> None:
    """The teacher agrees with these AI grades (several at once: an exercise's blank answers);
    or, where they gave full points on some criteria to several answers at once
    (services/full_points.py), with the points the answer has now. Those approved already stay
    so. All or none: 409 `grade_replaced` (not the answer's latest any more),
    `grade_out_of_date`, `grade_failed` (needs own points), `answer_has_own_points`,
    `copies_released`, and those of `check_in_review`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    check_in_review(session, exam)
    answers: dict[int, Answer] = {a.sheet.id: a for a in answers_of_exam(session, exam)}
    latest: dict[int, AIGrade] = {
        grade.id: grade for grade in latest_grades(session, list(answers)).values()
    }
    if replaced := [id for id in grade_ids if id not in latest]:
        raise _replaced(replaced)
    grades: list[AIGrade] = [latest[id] for id in dict.fromkeys(grade_ids)]
    check_copies_open(answers[g.answer_sheet_id].sheet.submission for g in grades)
    rubrics: dict[int, int | None] = confirmed_rubrics(exam)
    own: dict[int, HumanGrade] = own_grades(session, [g.answer_sheet_id for g in grades])
    checked: set[int] = checked_own(session, [given.id for given in own.values()])
    refused: dict[str, tuple[str, list[int]]] = {
        "grade_out_of_date": (
            "These answers have to be graded again first",
            [g.id for g in grades if not is_current(g, answers[g.answer_sheet_id], rubrics)],
        ),
        "grade_failed": (
            "The AI has no points for these answers: enter your own",
            [g.id for g in grades if g.outcome == "failed" and g.answer_sheet_id not in own],
        ),
        "answer_has_own_points": (
            "These answers have the teacher's own points",
            [
                g.id
                for g in grades
                if g.answer_sheet_id in own and own[g.answer_sheet_id].id in checked
            ],
        ),
    }
    for code, (message, ids) in refused.items():
        if ids:
            raise ConflictError(code=code, message=message, ids=ids)
    asked: dict[int, ReviewReason] = review_set_of(session, exam_id)
    before: set[int] = approved_grades(session, [g.id for g in grades])
    new: list[AIGrade] = [g for g in grades if g.answer_sheet_id in own or g.id not in before]
    for g in new:
        given: HumanGrade | None = own.get(g.answer_sheet_id)
        session.add(
            instance=ReviewItem(
                answer_sheet_id=g.answer_sheet_id,
                ai_grade_id=g.id,
                human_grade_id=given.id if given is not None else None,
                reason=asked.get(g.answer_sheet_id),
                outcome="approved" if given is None else "overridden",
            )
        )
    if new:
        audit.record(
            session, entity=exam, action="grades_approved", payload={"grades": [g.id for g in new]}
        )
    session.commit()


def take_back(session: Session, exam_id: int, grade_ids: Sequence[int]) -> None:
    """Takes approvals back (a slip of the keyboard): the answers are open again, also those
    approved with the teacher's own points (which stay). Grades of the exam that aren't approved
    are left alone. 409 `copies_released` and those of `check_in_review`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    check_in_review(session, exam)
    sheets: dict[int, AnswerSheet] = {a.sheet.id: a.sheet for a in answers_of_exam(session, exam)}
    own: list[int] = [given.id for given in own_grades(session, list(sheets)).values()]
    items: Sequence[ReviewItem] = session.scalars(
        select(ReviewItem).where(
            ReviewItem.ai_grade_id.in_(grade_ids),
            ReviewItem.answer_sheet_id.in_(sheets),
            or_(ReviewItem.outcome == "approved", ReviewItem.human_grade_id.in_(own)),
        )
    ).all()
    check_copies_open(sheets[item.answer_sheet_id].submission for item in items)
    for item in items:
        session.delete(instance=item)
    if items:
        audit.record(
            session,
            entity=exam,
            action="approvals_taken_back",
            payload={"grades": [item.ai_grade_id for item in items]},
        )
    session.commit()


@dataclass(frozen=True)
class OwnPoints:
    """What the teacher enters for an answer."""

    points: dict[str, Decimal]
    """By criterion id of the confirmed rubric."""
    comments: dict[str, str]
    """By criterion id, for the student; a missing one is empty."""
    feedback: str
    reason: OverrideReason | None
    note: str


def override(session: Session, sheet_id: int, ai_grade_id: int, given: OwnPoints) -> HumanGrade:
    """The teacher's own points for an answer, in the review set or not: from now on its result.
    Entering them again adds a row. `ai_grade_id`: the AI grade the teacher saw.

    409 `grade_replaced` (the AI graded it again meanwhile), `points_invalid` (they don't fit
    the confirmed rubric), `reason_missing` (the AI's points were changed), and those of
    `check_in_review`. Commits."""
    sheet: AnswerSheet | None = session.get(entity=AnswerSheet, ident=sheet_id)
    if sheet is None:
        raise NotFoundError("answer_sheet", sheet_id)
    exam: Exam = get_exam(session, sheet.submission.exam_id)
    check_in_review(session, exam)
    check_copies_open([sheet.submission])
    grade: AIGrade | None = latest_grades(session, [sheet_id]).get(sheet_id)
    if grade is None or grade.id != ai_grade_id:
        raise _replaced([ai_grade_id])
    exercise: Exercise = session.get_one(entity=Exercise, ident=sheet.exercise_id)
    own: HumanGrade = own_points(sheet, exercise, grade, given, kind="review_override")
    changed: bool = grade.outcome == "graded" and given.points != {
        str(item["criterion_id"]): Decimal(str(item["points"])) for item in grade.breakdown
    }
    if changed and given.reason is None:
        raise ConflictError(
            code="reason_missing", message="Say why the AI's points are changed", ids=[sheet_id]
        )
    if not changed:
        own.reason = None
    asked: ReviewReason | None = review_set_of(session, exam.id).get(sheet_id)
    store_own(session, own, grade)
    settle_own(session, own, asked)
    session.commit()
    return own


def own_points(
    sheet: AnswerSheet,
    exercise: Exercise,
    grade: AIGrade,
    given: OwnPoints,
    kind: Literal["review_override", "veto_regrade"],
) -> HumanGrade:
    """The teacher's points on the confirmed rubric, not stored yet. 409 `points_invalid` if they
    don't fit it."""
    version: RubricVersion | None = exercise.confirmed_rubric
    assert version is not None  # a graded exercise has one, and it's never deleted
    rubric: Rubric = Rubric.model_validate(obj=version.rubric)
    problems: list[str] = points_problems(rubric, exercise.point_step, given.points)
    if problems:
        raise ConflictError(code="points_invalid", message="; ".join(problems), ids=[sheet.id])
    return HumanGrade(
        answer_sheet=sheet,
        ai_grade_id=grade.id,
        rubric_version_id=version.id,
        kind=kind,
        points=sum(given.points.values(), start=Decimal(0)),
        breakdown=[
            {
                "criterion_id": c.id,
                "points": float(given.points[c.id]),
                "comment": given.comments.get(c.id, "").strip(),
            }
            for c in rubric.criteria
        ],
        feedback=given.feedback.strip(),
        reason=given.reason,
        note=given.note.strip(),
    )


def store_own(session: Session, own: HumanGrade, grade: AIGrade, **more: JSONValue) -> None:
    """Adds own points and their audit entry (with `more`). `grade`: the answer's latest AI
    grade. Whether the answer counts as checked is up to `settle_own`."""
    session.add(instance=own)
    session.flush()  # gives it its id
    audit.record(
        session,
        entity=own,
        action="created",
        payload={
            "points": float(own.points),
            "ai_points": float(grade.points) if grade.points is not None else None,
            "reason": own.reason,
            **more,
        },
    )


def settle_own(session: Session, own: HumanGrade, asked: ReviewReason | None) -> None:
    """The answer is checked, with these own points. `asked`: why it's in the review set."""
    session.add(
        instance=ReviewItem(
            answer_sheet_id=own.answer_sheet.id,
            ai_grade_id=own.ai_grade_id,
            human_grade_id=own.id,
            reason=asked,
            outcome="overridden",
        )
    )


def see_observation(session: Session, exam_id: int, observation_id: int, seen: bool) -> None:
    """The teacher has seen an AI observation (or takes that back). 404 if it isn't of one of the
    exam's current cohort passes; 409 of `check_in_review`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    check_in_review(session, exam)
    current: dict[int, CohortObservation] = {
        observation.id: observation
        for found in cohort.states(session, exam).values()
        for observation in cohort.current_observations(found)
    }
    observation: CohortObservation | None = current.get(observation_id)
    if observation is None:
        raise NotFoundError("cohort_observation", observation_id)
    exercise: Exercise = session.get_one(Exercise, observation.cohort_pass.exercise_id)
    check_form_open(exercise.form)
    if seen != (observation.acknowledged_at is not None):
        observation.acknowledged_at = utc_now() if seen else None
        audit.record(
            session,
            entity=exam,
            action="observation_seen" if seen else "observation_unseen",
            payload={"observation": observation.id, "type": observation.type},
        )
    session.commit()


def check_in_review(session: Session, exam: Exam) -> None:
    """409 `class_archived`, `module_archived`, `exam_not_in_review` (an evaluation exam never
    is: there the teacher's points are for comparing, services/reference_points.py)."""
    check_course_active(session, exam)
    if exam.is_evaluation or ExamStatus(exam.status) != ExamStatus.REVIEW:
        raise ConflictError(
            code="exam_not_in_review",
            message=f"Exam {exam.exam_code} isn't in the review",
            ids=[exam.id],
        )


def approved_grades(session: Session, grade_ids: Sequence[int]) -> set[int]:
    """Those of these AI grades that are approved."""
    return set(
        session.scalars(
            select(ReviewItem.ai_grade_id).where(
                ReviewItem.ai_grade_id.in_(grade_ids), ReviewItem.outcome == "approved"
            )
        )
    )


def checked_own(session: Session, own_ids: Sequence[int]) -> set[int]:
    """Those of these own points the teacher has looked at the answer for: entered in the panel,
    or approved there. Full points on some criteria, given to several answers at once, aren't
    yet: the rest of the answer still has to be checked."""
    found = session.scalars(
        select(ReviewItem.human_grade_id).where(ReviewItem.human_grade_id.in_(own_ids))
    )
    return {id for id in found if id is not None}


def _replaced(grade_ids: list[int]) -> ConflictError:
    return ConflictError(
        code="grade_replaced", message="The answer has a newer AI grade", ids=grade_ids
    )
