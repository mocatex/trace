"""Contested exercises of a released exam (spec §4.8): the files students hand in, and what they
contest. Without any points: the teacher grades these answers again without seeing the old ones."""

from datetime import date, datetime
from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.grading import StudentNameOut
from trace_app.db.models.exam import Exam
from trace_app.services import vetoes
from trace_app.services.exams import get_exam
from trace_app.services.vetoes import Contested, Outcome, VetoText

router = APIRouter(tags=["vetoes"], responses=ERROR_RESPONSES)


class _StudentOut(StudentNameOut):
    model_config = ConfigDict(from_attributes=True)


class VetoItemOut(BaseModel):
    id: int
    copy_id: int
    student: _StudentOut | None
    exercise_id: int
    exercise_label: str
    exercise_title: str | None
    reason: str
    """The student's words."""
    filed_at: datetime
    """When the file was made, by the clock of the student's device."""
    late: bool
    regraded: bool


class VetoesOut(BaseModel):
    items: list[VetoItemOut]
    """By student, then in the exam's order."""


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
    student: _StudentOut | None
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
    get_exam(session, exam_id)
    return VetoesOut(items=[_item_out(c) for c in vetoes.contested(session, exam_id)])


@router.post(path="/exams/{exam_id}/vetoes")
def import_vetoes(exam_id: int, body: VetoImportIn, session: SessionDep) -> VetoImportOut:
    """Reads what students handed in. A late file changes nothing until it comes again with
    `accept_late`. 409 `exam_not_released`."""
    files = [VetoText(f.name, f.text, f.accept_late) for f in body.files]
    results = vetoes.import_files(session, exam_id, files)
    return VetoImportOut(
        results=[ImportResultOut.model_validate(obj=r) for r in results],
        items=get_vetoes(exam_id, session).items,
    )


@router.delete(path="/vetoes/{item_id}")
def remove_veto(item_id: int, session: SessionDep) -> VetoesOut:
    """The exercise isn't contested any more. 409 `veto_regraded`, `exam_not_released`."""
    exam: Exam = vetoes.remove(session, item_id)
    return get_vetoes(exam.id, session)


def _item_out(found: Contested) -> VetoItemOut:
    item = found.item
    student = item.submission.student
    return VetoItemOut(
        id=item.id,
        copy_id=item.submission_id,
        student=_StudentOut.model_validate(obj=student) if student is not None else None,
        exercise_id=item.exercise_id,
        exercise_label=item.exercise.label,
        exercise_title=item.exercise.title,
        reason=item.reason,
        filed_at=item.filed_at,
        late=item.late,
        regraded=found.regraded,
    )
