"""/api/settings: preferences changed in the UI."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from trace_app.api.deps import SessionDep, SettingsDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.config import Settings
from trace_app.domain.exam_settings import ExamSettings
from trace_app.llm.fake import FakeSettings
from trace_app.services import exams, fake_grader
from trace_app.services.errors import ConflictError

router = APIRouter(prefix="/settings", tags=["settings"], responses=ERROR_RESPONSES)


@router.get(path="/exam-defaults")
def get_exam_defaults(session: SessionDep) -> ExamSettings:
    """What every new exam starts with."""
    return exams.get_exam_defaults(session)


@router.put(path="/exam-defaults")
def set_exam_defaults(body: ExamSettings, session: SessionDep) -> ExamSettings:
    """Only new exams use them; existing exams keep their settings."""
    return exams.set_exam_defaults(session, defaults=body)


class FakeGraderIn(BaseModel):
    delay_seconds: float = Field(ge=0, le=30)
    """How long each answer takes."""
    flag_percent: int = Field(ge=0, le=100)
    """Share of the answers it flags as ambiguous."""
    invalid_percent: int = Field(ge=0, le=100)
    """Share of the attempts whose points don't add up (rejected, then tried once more)."""


class FakeGraderOut(FakeGraderIn):
    usage_limit_until: datetime | None
    """Until then every call hits the usage limit."""


@router.get(path="/fake-grader")
def get_fake_grader(session: SessionDep, settings: SettingsDep) -> FakeGraderOut:
    """Only while TRACE runs with the fake grader: 409 `fake_grader_off` otherwise."""
    _check_fake(settings)
    return _fake_out(fake_grader.get_fake_grader(session))


@router.put(path="/fake-grader")
def set_fake_grader(
    body: FakeGraderIn, session: SessionDep, settings: SettingsDep
) -> FakeGraderOut:
    """Takes effect at the next answer, also in a running run."""
    _check_fake(settings)
    return _fake_out(
        fake_grader.set_fake_grader(
            session,
            delay_seconds=body.delay_seconds,
            flag_percent=body.flag_percent,
            invalid_percent=body.invalid_percent,
        )
    )


@router.post(path="/fake-grader/usage-limit")
def hit_usage_limit(session: SessionDep, settings: SettingsDep) -> FakeGraderOut:
    """For a minute every call hits the usage limit: a running run pauses, then goes on."""
    _check_fake(settings)
    return _fake_out(fake_grader.hit_usage_limit(session))


def _check_fake(settings: Settings) -> None:
    if settings.grader_backend != "fake":
        raise ConflictError(
            code="fake_grader_off", message="TRACE doesn't run with the fake grader"
        )


def _fake_out(found: FakeSettings) -> FakeGraderOut:
    return FakeGraderOut(
        delay_seconds=found.delay_seconds,
        flag_percent=found.flag_percent,
        invalid_percent=found.invalid_percent,
        usage_limit_until=found.usage_limit_until,
    )
