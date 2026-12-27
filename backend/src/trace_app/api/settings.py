"""/api/settings: preferences changed in the UI. The AI provider's are in `api.ai`."""

from fastapi import APIRouter

from trace_app.api.deps import SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.domain.exam_settings import ExamSettings
from trace_app.services import exams

router = APIRouter(prefix="/settings", tags=["settings"], responses=ERROR_RESPONSES)


@router.get(path="/exam-defaults")
def get_exam_defaults(session: SessionDep) -> ExamSettings:
    """What every new exam starts with."""
    return exams.get_exam_defaults(session)


@router.put(path="/exam-defaults")
def set_exam_defaults(body: ExamSettings, session: SessionDep) -> ExamSettings:
    """Only new exams use them; existing exams keep their settings."""
    return exams.set_exam_defaults(session, defaults=body)
