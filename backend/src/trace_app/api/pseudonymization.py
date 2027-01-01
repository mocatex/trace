"""The Grading step's gate: warnings, samples as the AI gets them, confirm and back."""

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from trace_app.api.answer_sheets import AnswerSheetOut, sheet_out
from trace_app.api.deps import DataDirDep, SessionDep, WritingSessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.exams import ExamOut, exam_out
from trace_app.db.models.exam import Exam
from trace_app.services import answer_sheets, pseudonymization
from trace_app.services.answer_sheets import CutProblems
from trace_app.services.exams import get_exam
from trace_app.services.pseudonymization import Sample
from trace_app.services.scans import copies_in_strip_order

router = APIRouter(tags=["pseudonymization"], responses=ERROR_RESPONSES)


class MissingPartOut(BaseModel):
    exercise_id: int
    page: int
    """The page the region is on, which the copy doesn't have."""


class CutProblemsOut(BaseModel):
    """A copy whose answers don't all reach the AI as drawn."""

    copy_id: int
    copy_number: int
    """As on the Scans step: "Copy 7"."""
    form_id: int
    missing: list[MissingPartOut]
    extra_pages: list[int]
    """Pages after the printed ones that no answer region covers."""


@router.get(path="/exams/{exam_id}/cut-problems")
def cut_problems(exam_id: int, session: SessionDep) -> list[CutProblemsOut]:
    """Only warnings: confirming is possible anyway. An answer without its page is then not
    sent but put in the review with a flag (M7)."""
    exam: Exam = get_exam(session, exam_id)
    found: list[CutProblems] = answer_sheets.cut_problems(session, exam)
    numbers: dict[int, int] = _numbers(session, exam)
    return sorted(
        (
            CutProblemsOut(
                copy_id=problem.copy_id,
                copy_number=numbers[problem.copy_id],
                form_id=problem.form_id,
                missing=[MissingPartOut(exercise_id=e, page=p) for e, p in problem.missing],
                extra_pages=problem.extra_pages,
            )
            for problem in found
        ),
        key=lambda problem: problem.copy_number,
    )


class SampleOut(BaseModel):
    copy_id: int
    copy_number: int
    answer: AnswerSheetOut
    """Its pictures are exactly what the AI gets, with its pseudonym."""


@router.get(path="/exams/{exam_id}/samples")
def samples(
    exam_id: int,
    session: WritingSessionDep,
    data_dir: DataDirDep,
    seed: Annotated[int, Query(ge=0)] = 0,
) -> list[SampleOut]:
    """One random answer per exercise of every variant with copies (the same for the same
    `seed`), preferably one that would be sent (not blank, all parts on the copy)."""
    found: list[Sample] = pseudonymization.samples(session, data_dir, exam_id, seed)
    numbers: dict[int, int] = _numbers(session, get_exam(session, exam_id))
    return [
        SampleOut(
            copy_id=sample.copy_id,
            copy_number=numbers[sample.copy_id],
            answer=sheet_out(sample.answer),
        )
        for sample in found
    ]


@router.post(path="/exams/{exam_id}/confirm-pseudonymization")
def confirm(exam_id: int, session: SessionDep) -> ExamOut:
    """ingest → grading, once everything is ready (409 `not_ready` otherwise): from then on the
    AI may get the answers, by their pseudonyms only. Scans, regions, students and the
    exercises' content are locked."""
    return exam_out(session, pseudonymization.confirm(session, exam_id))


@router.post(path="/exams/{exam_id}/back-to-scans")
def back_to_scans(exam_id: int, session: SessionDep) -> ExamOut:
    """grading, review or released → ingest, for a late scan; grading then needs a new
    confirmation."""
    return exam_out(session, pseudonymization.back_to_scans(session, exam_id))


@router.post(path="/exams/{exam_id}/back-to-released")
def back_to_released(exam_id: int, session: SessionDep) -> ExamOut:
    """ingest → released, if the late exam doesn't take place after all. 409
    `late_scans_there`, `exam_not_released`."""
    return exam_out(session, pseudonymization.back_to_released(session, exam_id))


def _numbers(session: Session, exam: Exam) -> dict[int, int]:
    return {
        copy.id: number for number, copy in enumerate(copies_in_strip_order(session, exam), start=1)
    }
