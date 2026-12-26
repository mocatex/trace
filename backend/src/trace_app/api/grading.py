"""The grading run of an exam (Grading step): start it, and how far it is."""

from datetime import datetime

from fastapi import APIRouter, status
from pydantic import BaseModel

from trace_app.api.deps import SessionDep, SettingsDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.jobs import JobOut
from trace_app.llm.graders import grader_available
from trace_app.services import grading
from trace_app.services.grading import GradingProgress

router = APIRouter(tags=["grading"], responses=ERROR_RESPONSES)


class GradingOut(BaseModel):
    """Counts of the exam's answers by their current result."""

    answers: int
    graded: int
    """By the AI."""
    blank: int
    """0 points, not sent."""
    by_hand: int
    """No usable result from the AI, or a page missing: the teacher grades them."""
    flagged: int
    """Graded by the AI, with a flag for the review."""
    stale: int
    """Graded on an older rubric or picture: graded again by the next run."""
    open: int
    """Not graded yet."""
    run: JobOut | None
    """The latest run."""


class RunIn(BaseModel):
    start_at: datetime | None = None
    """Later: the run waits until then. Empty: now."""
    end_at: datetime | None = None
    """The run pauses by itself at this time."""


def _out(found: GradingProgress) -> GradingOut:
    return GradingOut(
        answers=found.answers,
        graded=found.graded,
        blank=found.blank,
        by_hand=found.by_hand,
        flagged=found.flagged,
        stale=found.stale,
        open=found.open,
        run=JobOut.model_validate(found.job) if found.job is not None else None,
    )


@router.get(path="/exams/{exam_id}/grading")
def get_grading(exam_id: int, session: SessionDep) -> GradingOut:
    return _out(grading.progress(session, exam_id))


@router.post(path="/exams/{exam_id}/grading/run", status_code=status.HTTP_201_CREATED)
def start_run(exam_id: int, body: RunIn, session: SessionDep, settings: SettingsDep) -> GradingOut:
    """Grades every answer without a current result. 409 `exam_not_grading`,
    `grading_running`, `grader_unavailable`, `not_pseudonymized`, `job_end_before_start`."""
    grading.start(
        session,
        exam_id,
        grader_ready=grader_available(settings.grader_backend),
        start_at=body.start_at,
        end_at=body.end_at,
    )
    return _out(grading.progress(session, exam_id))
