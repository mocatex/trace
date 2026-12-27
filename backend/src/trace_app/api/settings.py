"""/api/settings: preferences changed in the UI."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from trace_app.api.deps import ClaudeCliDep, SessionDep, SessionsDep, SettingsDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.config import Settings
from trace_app.domain.exam_settings import ExamSettings
from trace_app.llm.claude_cli import ClaudeCli, ClaudeCliStatus
from trace_app.llm.claude_code import CliReport
from trace_app.llm.fake import FakeSettings
from trace_app.services import claude_code, exams, fake_grader
from trace_app.services.claude_code import ClaudeCodeIssue, ClaudeCodeSettings, ModelSetting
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


class ClaudeCodeOut(BaseModel):
    in_container: bool
    """False when TRACE runs natively: Claude Code runs only in TRACE's Docker container."""
    in_use: bool
    """TRACE grades with Claude Code (`TRACE_GRADER_BACKEND=cli`)."""
    version: str | None
    """Installed version; None if it doesn't run."""
    expected_version: str | None
    """The version TRACE's image pins."""
    logged_in: bool
    """What Claude Code says. With a token (`claude setup-token`) it says so for any token,
    even an invalid one: only a call shows that (`report`)."""
    auth_method: str | None
    """How: "claude.ai" (a login), "oauth_token" (the token from .env), or another."""
    grading: ModelSetting | None
    """None until Claude Code was first used."""
    preparing: ModelSetting | None
    models_from: Literal["account", "built_in"] | None
    """"built_in": chosen from Claude Code's built-in list, all a token can see."""
    report: CliReport | None
    """What the last call told about the connection: login expiry, usage windows, a problem."""
    issue: ClaudeCodeIssue | None
    """The most important thing to fix; None if nothing."""


@router.get(path="/claude-code")
def get_claude_code(
    session: SessionDep, settings: SettingsDep, claude_cli: ClaudeCliDep
) -> ClaudeCodeOut:
    """Claude Code's state for Settings. Asks Claude Code itself at most once a minute."""
    return _claude_code_out(session, settings, claude_cli)


@router.post(path="/claude-code/check")
def check_claude_code(
    sessions: SessionsDep, settings: SettingsDep, claude_cli: ClaudeCliDep
) -> ClaudeCodeOut:
    """One tiny call with the grading model (a few dozen tokens): does the login work, may the
    account use the model, when does the login expire, how full is the usage window. 409
    `not_in_container` when TRACE runs natively."""
    if claude_cli is None:
        raise ConflictError(
            code="not_in_container", message="Claude Code runs only in TRACE's Docker container"
        )
    claude_code.check(sessions, claude_cli, now=datetime.now(tz=UTC))
    with sessions() as session:
        return _claude_code_out(session, settings, claude_cli)


def _claude_code_out(
    session: Session, settings: Settings, claude_cli: ClaudeCli | None
) -> ClaudeCodeOut:
    if claude_cli is None:
        return ClaudeCodeOut(
            in_container=False,
            in_use=False,
            version=None,
            expected_version=None,
            logged_in=False,
            auth_method=None,
            grading=None,
            preparing=None,
            models_from=None,
            report=None,
            issue=None,
        )
    status: ClaudeCliStatus = claude_cli.status()
    chosen: ClaudeCodeSettings | None = claude_code.get_settings(session)
    report: CliReport | None = claude_code.get_report(session)
    return ClaudeCodeOut(
        in_container=True,
        in_use=settings.grader_backend == "cli",
        version=status.version,
        expected_version=status.expected_version,
        logged_in=status.logged_in,
        auth_method=status.auth_method,
        grading=chosen.grading if chosen is not None else None,
        preparing=chosen.preparing if chosen is not None else None,
        models_from=chosen.listed_from if chosen is not None else None,
        report=report,
        issue=claude_code.issue(status, report, now=datetime.now(tz=UTC)),
    )
