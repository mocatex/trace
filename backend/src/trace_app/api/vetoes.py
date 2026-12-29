"""Contested exercises of a released exam (spec §4.8): the files students hand in, what they
contest, and grading these answers again. Without names, and without the old points until all are
graded again: the teacher shouldn't be influenced by either."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from trace_app.api.answer_sheets import AnswerPartOut, parts_out
from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import CriterionOut, criteria_out
from trace_app.api.review import OwnCriterionIn
from trace_app.db.models.exam import Exam
from trace_app.domain.points import Points, PositivePoints
from trace_app.services import veto_regrades, vetoes
from trace_app.services.exams import get_exam
from trace_app.services.release import reports_of
from trace_app.services.review import OwnPoints
from trace_app.services.scans import copies_in_strip_order
from trace_app.services.veto_regrades import Contested, Overview, ToRegrade, VetoState
from trace_app.services.vetoes import Outcome, VetoText

router = APIRouter(tags=["vetoes"], responses=ERROR_RESPONSES)


class ChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    before: Points | None
    after: Points | None


class VetoItemOut(BaseModel):
    id: int
    copy_id: int
    copy_number: int
    exercise_id: int
    exercise_label: str
    exercise_title: str | None
    variant: str | None
    max_points: PositivePoints
    reason: str
    """The student's words."""
    filed_at: datetime
    """When the file was made, by the clock of the student's device."""
    late: bool
    state: VetoState
    points: ChangeOut | None
    """Only once `compared`."""


class MarkChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    copy_id: int
    copy_number: int
    mark: ChangeOut


class VetoesOut(BaseModel):
    items: list[VetoItemOut]
    """In the exam's order, then by copy number."""
    marks: list[MarkChangeOut]
    """The copies whose contested exercises are all compared."""
    contest_until: date | None
    """The last day anyone can contest; None: no deadline is set."""


class VetoTextIn(BaseModel):
    name: Annotated[str, Field(max_length=300)]
    """The file's name; empty: pasted as text."""
    text: Annotated[str, Field(max_length=500_000)]
    accept_late: bool = False
    """The teacher accepts it although it was made after the deadline."""


class VetoImportIn(BaseModel):
    files: Annotated[list[VetoTextIn], Field(min_length=1, max_length=200)]


class ImportResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    outcome: Outcome
    added: int
    """Exercises not contested before; of a late file: what accepting it would add."""
    changed: int
    """Contested before, now with a newer reason."""
    filed_on: date | None
    deadline: date | None
    exam_code: str | None
    """The exam it belongs to, if that's another one."""


class VetoImportOut(VetoesOut):
    results: list[ImportResultOut]
    """One per file, in their order."""


@router.get(path="/exams/{exam_id}/vetoes")
def get_vetoes(exam_id: int, session: SessionDep) -> VetoesOut:
    found: Overview = veto_regrades.overview(session, exam_id)
    return VetoesOut(
        items=[_item_out(c) for c in found.items],
        marks=[MarkChangeOut.model_validate(obj=m) for m in found.marks],
        contest_until=max(
            (r.deadline for r in reports_of(session, exam_id) if r.deadline is not None),
            default=None,
        ),
    )


@router.post(path="/exams/{exam_id}/vetoes")
def import_vetoes(exam_id: int, body: VetoImportIn, session: SessionDep) -> VetoImportOut:
    """Reads what students handed in. A late file changes nothing until it comes again with
    `accept_late`. 409 `exam_not_released`."""
    files = [VetoText(f.name, f.text, f.accept_late) for f in body.files]
    results = vetoes.import_files(session, exam_id, files)
    now: VetoesOut = get_vetoes(exam_id, session)
    return VetoImportOut(
        results=[ImportResultOut.model_validate(obj=r) for r in results],
        items=now.items,
        marks=now.marks,
        contest_until=now.contest_until,
    )


@router.post(path="/exams/{exam_id}/vetoes/compare")
def compare_vetoes(exam_id: int, session: SessionDep) -> VetoesOut:
    """Shows the old points; the new ones count from now on and are fixed. 409 `vetoes_open`,
    `exam_not_released`."""
    veto_regrades.compare(session, exam_id)
    return get_vetoes(exam_id, session)


@router.delete(path="/vetoes/{item_id}")
def remove_veto(item_id: int, session: SessionDep) -> VetoesOut:
    """The exercise isn't contested any more. 409 `veto_regraded`, `exam_not_released`."""
    exam: Exam = vetoes.remove(session, item_id)
    return get_vetoes(exam.id, session)


class GivenCriterionOut(BaseModel):
    criterion_id: str
    points: Points
    comment: str


class GivenOut(BaseModel):
    breakdown: list[GivenCriterionOut]
    feedback: str


class VetoAnswerOut(BaseModel):
    """A contested answer to grade again: nothing of its old result."""

    id: int
    copy_number: int
    exercise_id: int
    reason: str
    max_points: PositivePoints
    point_step: PositivePoints
    criteria: list[CriterionOut]
    parts: list[AnswerPartOut]
    given: GivenOut | None
    """What the teacher entered here already."""


@router.get(path="/vetoes/{item_id}")
def get_veto(item_id: int, session: SessionDep) -> VetoAnswerOut:
    found: ToRegrade = veto_regrades.to_regrade(session, item_id)
    item, given = found.item, found.given
    copies = copies_in_strip_order(session, get_exam(session, item.submission.exam_id))
    return VetoAnswerOut(
        id=item.id,
        copy_number=[copy.id for copy in copies].index(item.submission_id) + 1,
        exercise_id=item.exercise_id,
        reason=item.reason,
        max_points=item.exercise.max_points,
        point_step=item.exercise.point_step,
        criteria=criteria_out(item.exercise),
        parts=parts_out(found.answer),
        given=GivenOut(
            breakdown=[GivenCriterionOut.model_validate(obj=c) for c in given.breakdown],
            feedback=given.feedback,
        )
        if given is not None
        else None,
    )


class VetoGradeIn(BaseModel):
    breakdown: dict[str, OwnCriterionIn]
    """By criterion id: every criterion of the confirmed rubric."""
    feedback: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)
    ]
    """The teacher's answer to the student's reason."""


@router.post(path="/vetoes/{item_id}/grade", status_code=status.HTTP_201_CREATED)
def regrade_veto(item_id: int, body: VetoGradeIn, session: SessionDep) -> VetoesOut:
    """New points for a contested answer, or a correction of them. 409 `veto_compared`,
    `points_invalid`, `exam_not_released`."""
    exam: Exam = veto_regrades.regrade(
        session,
        item_id,
        OwnPoints(
            points={id: Decimal(c.points) for id, c in body.breakdown.items()},
            comments={id: c.comment for id, c in body.breakdown.items()},
            feedback=body.feedback,
            reason=None,
            note="",
        ),
    )
    return get_vetoes(exam.id, session)


def _item_out(found: Contested) -> VetoItemOut:
    item = found.item
    return VetoItemOut(
        id=item.id,
        copy_id=item.submission_id,
        copy_number=found.copy_number,
        exercise_id=item.exercise_id,
        exercise_label=item.exercise.label,
        exercise_title=item.exercise.title,
        variant=found.variant,
        max_points=item.exercise.max_points,
        reason=item.reason,
        filed_at=item.filed_at,
        late=item.late,
        state=found.state,
        points=ChangeOut.model_validate(obj=found.points) if found.points is not None else None,
    )
