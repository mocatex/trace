"""/api/settings/ai: the AI provider TRACE grades with (Settings > AI): its connection, models
and last call, the models it offers and the teacher's choice, "Check connection", the login from
TRACE's web page, and each provider's own options.

Provider-neutral except for the last part: each provider has its own options and its own route
for them (`/claude-code`, `/fake`); a new provider adds one.
"""

from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from trace_app.api.deps import ProviderDep, SelfTestsDep, SessionDep, SessionsDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.db.engine import end_transaction
from trace_app.llm.backend import ModelOption
from trace_app.llm.claude_code_provider import ClaudeCodeOptions
from trace_app.llm.fake import FakeSettings
from trace_app.llm.provider import (
    Connection,
    ConnectionReport,
    Credentials,
    ListedFrom,
    LoginAttempt,
    ModelChoice,
    Provider,
    ProviderId,
    ProviderIssue,
    ProviderSettings,
    Remedy,
    Task,
)
from trace_app.services import ai, fake_grader, self_test
from trace_app.services.errors import ConflictError
from trace_app.services.self_test import SelfTestRun, SelfTestSummary

router = APIRouter(prefix="/settings/ai", tags=["ai"], responses=ERROR_RESPONSES)


class LoginOut(BaseModel):
    url: str
    """Opened by the teacher; claude.ai then shows the code to paste back."""
    expires_at: datetime


class ClaudeCodeOut(BaseModel):
    """Claude Code's own options."""

    allow_extra_usage: bool
    token_created_on: date | None
    token_expires_at: datetime | None
    """A year after `token_created_on`."""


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


class AiOut(BaseModel):
    provider: ProviderId
    available: bool
    """It can run here at all (Claude Code only in TRACE's Docker container)."""
    version: str | None
    """Its software's version, where it has one (Claude Code's CLI)."""
    expected_version: str | None
    credentials: Credentials
    expires_at: datetime | None
    """When the credentials run out, as far as known."""
    can_log_in: bool
    """It offers a login from TRACE's web page."""
    login: LoginOut | None
    """A login in progress."""
    grading: ModelChoice | None
    """None until the provider was first used."""
    preparing: ModelChoice | None
    models_from: Literal["account", "built_in"] | None
    """"built_in": picked from a list the provider ships with (Claude Code with a token)."""
    report: ConnectionReport | None
    """What the last call told about the connection: usage windows, a problem."""
    issue: ProviderIssue | None
    """The most important thing to fix; None if nothing."""
    claude_code: ClaudeCodeOut | None
    """Only for Claude Code."""
    fake: FakeGraderOut | None
    """Only for the fake grader."""
    can_self_test: bool
    """It has a self-test (Claude Code in TRACE's container)."""
    last_self_test: SelfTestSummary | None
    """When the last self-test ran and whether it passed; None before the first."""


@router.get(path="")
def get_ai(session: SessionDep, provider: ProviderDep) -> AiOut:
    """The provider's state for Settings. Asks its software at most once a minute. 409
    `no_ai_provider` for a provider TRACE doesn't have yet."""
    return _out(session, _provider(provider))


@router.post(path="/check")
def check(sessions: SessionsDep, provider: ProviderDep) -> AiOut:
    """One tiny call with the grading model (a few dozen tokens): do the credentials work, may
    the account use the model, how full is the usage window."""
    found: Provider = _provider(provider)
    ai.check(sessions, found, now=_now())
    with sessions() as session:
        return _out(session, found)


class ModelsOut(BaseModel):
    models: list[ModelOption]
    """Current models first, then the older ones (`older`), as the provider lists them."""
    source: ListedFrom
    """"built_in": only the list the provider ships with (Claude Code with the token)."""
    newer: dict[Task, ModelOption]
    """Per task, a newer model of the kind chosen (Opus 5.7 for Opus 5.6); missing if none."""


@router.get(path="/models")
def list_models(sessions: SessionsDep, provider: ProviderDep) -> ModelsOut:
    """What the provider offers (asked at most every few minutes; no model is called). 409
    `models_unavailable` with the provider's words."""
    found: ai.Models = ai.list_models(sessions, _provider(provider))
    current: list[ModelOption] = [item for item in found.listing.models if not item.older]
    older: list[ModelOption] = [item for item in found.listing.models if item.older]
    return ModelsOut(models=current + older, source=found.listing.source, newer=found.newer)


class ModelChoiceIn(BaseModel):
    model: str = Field(min_length=1, max_length=200)
    effort: str | None = Field(max_length=40)
    """One of the model's effort levels; None for a model without any."""


@router.put(path="/models/{task}")
def choose_model(
    task: Task, body: ModelChoiceIn, sessions: SessionsDep, provider: ProviderDep
) -> AiOut:
    """The teacher's model for `task`, kept until they change it: TRACE never switches by
    itself. 409 `model_not_offered`, `effort_not_offered`, `models_unavailable`."""
    found: Provider = _provider(provider)
    ai.choose_model(sessions, found, task, body.model, body.effort)
    with sessions() as session:
        return _out(session, found)


@router.post(path="/login")
def start_login(session: SessionDep, provider: ProviderDep) -> AiOut:
    """Starts a login from TRACE's web page (ending one in progress): `login.url` is the link
    to open. 409 `no_login`, `login_failed`."""
    found: Provider = _provider(provider)
    ai.start_login(found, now=_now())
    return _out(session, found)


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=4000)
    """What claude.ai shows after logging in (or the link the browser landed on)."""


@router.post(path="/login/code")
def finish_login(body: CodeIn, sessions: SessionsDep, provider: ProviderDep) -> AiOut:
    """Hands over the pasted code. 409 `login_failed` with the provider's words; the attempt is
    over either way."""
    found: Provider = _provider(provider)
    ai.finish_login(sessions, found, body.code)
    with sessions() as session:
        return _out(session, found)


@router.delete(path="/login")
def cancel_login(session: SessionDep, provider: ProviderDep) -> AiOut:
    found: Provider = _provider(provider)
    ai.cancel_login(found)
    return _out(session, found)


@router.post(path="/logout")
def logout(session: SessionDep, provider: ProviderDep) -> AiOut:
    """Ends the stored login; the token from .env (if any) is used again. 409 `logout_failed`."""
    found: Provider = _provider(provider)
    ai.logout(found)
    return _out(session, found)


class ClaudeCodeIn(BaseModel):
    """All of Claude Code's options: a PUT replaces them, so none has a default."""

    token_created_on: date | None
    """When the token in .env was created; None if unknown."""
    allow_extra_usage: bool

    @field_validator("token_created_on")
    @classmethod
    def _not_in_the_future(cls, value: date | None) -> date | None:
        if value is not None and value > datetime.now(tz=UTC).date():
            raise ValueError("The token can't be created in the future")
        return value


@router.put(path="/claude-code")
def set_claude_code(body: ClaudeCodeIn, session: SessionDep, provider: ProviderDep) -> AiOut:
    """409 `not_claude_code` unless TRACE grades with Claude Code."""
    found: Provider = _provider(provider)
    if found.id != "claude_code":
        raise ConflictError(code="not_claude_code", message="TRACE doesn't grade with Claude Code")
    options = ClaudeCodeOptions(
        allow_extra_usage=body.allow_extra_usage, token_created_on=body.token_created_on
    )
    ai.set_options(session, found.id, options.json())
    return _out(session, found)


@router.put(path="/fake")
def set_fake_grader(body: FakeGraderIn, session: SessionDep, provider: ProviderDep) -> AiOut:
    """Takes effect at the next answer, also in a running run. 409 `fake_grader_off` unless
    TRACE runs with the fake grader."""
    found: Provider = _fake(provider)
    fake_grader.set_fake_grader(
        session,
        delay_seconds=body.delay_seconds,
        flag_percent=body.flag_percent,
        invalid_percent=body.invalid_percent,
    )
    return _out(session, found)


@router.post(path="/fake/usage-limit")
def hit_usage_limit(session: SessionDep, provider: ProviderDep) -> AiOut:
    """For a minute every call hits the usage limit: a running run pauses, then goes on."""
    found: Provider = _fake(provider)
    fake_grader.hit_usage_limit(session)
    return _out(session, found)


class SelfTestIn(BaseModel):
    with_grading: bool = False
    """Also the three small paid calls (about 8k tokens)."""


class CheckOut(BaseModel):
    id: str
    """e.g. "version", "grade"."""
    state: Literal["waiting", "running", "passed", "failed"]
    values: dict[str, str]
    """What it found (e.g. points and tokens), for the sentence Settings shows."""
    problem: str
    """What went wrong, in the provider's own words where it gave any."""
    remedy: Remedy | None
    resume_at: datetime | None
    """For "wait": when the usage window resets."""


class SelfTestOut(BaseModel):
    with_grading: bool
    started_at: datetime
    finished_at: datetime | None
    passed: bool | None
    """None while it runs."""
    needs_update: bool
    """Something failed that only a TRACE update fixes."""
    checks: list[CheckOut]
    report: str | None
    """Once it failed: versions and outcomes in Markdown, for an issue on GitHub."""


@router.get(path="/self-test")
def get_self_test(self_tests: SelfTestsDep, provider: ProviderDep) -> SelfTestOut | None:
    """The running or last self-test since TRACE started; None if there was none."""
    run: SelfTestRun | None = self_tests.current(_provider(provider).id)
    return _self_test_out(run) if run is not None else None


@router.post(path="/self-test")
def start_self_test(
    body: SelfTestIn, sessions: SessionsDep, self_tests: SelfTestsDep, provider: ProviderDep
) -> SelfTestOut:
    """Starts it in the background; GET shows each check as it finishes. 409
    `self_test_running` while one runs, `no_self_test` for a provider without one."""
    run: SelfTestRun = self_tests.start(sessions, _provider(provider), body.with_grading)
    return _self_test_out(run)


def _self_test_out(run: SelfTestRun) -> SelfTestOut:
    checks: list[CheckOut] = []
    for check in run.checks:
        result = check.result
        state: Literal["waiting", "running", "passed", "failed"] = (
            "running" if check.running else "waiting"
        )
        if result is not None:
            state = "passed" if result.passed else "failed"
        checks.append(
            CheckOut(
                id=check.id,
                state=state,
                values=result.values if result is not None else {},
                problem=result.problem if result is not None else "",
                remedy=result.remedy if result is not None else None,
                resume_at=result.resume_at if result is not None else None,
            )
        )
    return SelfTestOut(
        with_grading=run.with_grading,
        started_at=run.started_at,
        finished_at=run.finished_at,
        passed=run.passed,
        needs_update=run.needs_update,
        checks=checks,
        report=run.report() if run.passed is False else None,
    )


def _now() -> datetime:
    return datetime.now(tz=UTC)


def _provider(provider: Provider | None) -> Provider:
    if provider is None:
        raise ConflictError(
            code="no_ai_provider", message="TRACE has no AI provider for this grader setting yet"
        )
    return provider


def _fake(provider: Provider | None) -> Provider:
    found: Provider = _provider(provider)
    if found.id != "fake":
        raise ConflictError(
            code="fake_grader_off", message="TRACE doesn't run with the fake grader"
        )
    return found


def _out(session: Session, provider: Provider) -> AiOut:
    now: datetime = _now()
    settings: ProviderSettings = ai.get_settings(session, provider.id)
    end_transaction(session)  # asking Claude Code can take seconds: others may write meanwhile
    connection: Connection = provider.connection(settings)
    report: ConnectionReport | None = ai.get_report(session, provider.id)
    attempt: LoginAttempt | None = (
        provider.login.attempt(now) if provider.login is not None else None
    )
    return AiOut(
        provider=provider.id,
        available=provider.available,
        version=connection.version,
        expected_version=connection.expected_version,
        credentials=connection.credentials,
        expires_at=connection.expires_at,
        can_log_in=provider.login is not None,
        login=LoginOut(url=attempt.url, expires_at=attempt.expires_at)
        if attempt is not None
        else None,
        grading=settings.grading,
        preparing=settings.preparing,
        models_from=settings.listed_from,
        report=report,
        issue=ai.issue(connection, report, now),
        claude_code=_claude_code(settings) if provider.id == "claude_code" else None,
        fake=_fake_out(FakeSettings.of(settings.options)) if provider.id == "fake" else None,
        can_self_test=provider.self_test(settings, with_grading=False) is not None,
        last_self_test=self_test.get_summary(session, provider.id),
    )


def _claude_code(settings: ProviderSettings) -> ClaudeCodeOut:
    options: ClaudeCodeOptions = ClaudeCodeOptions.of(settings.options)
    return ClaudeCodeOut(
        allow_extra_usage=options.allow_extra_usage,
        token_created_on=options.token_created_on,
        token_expires_at=options.token_expires_at,
    )


def _fake_out(found: FakeSettings) -> FakeGraderOut:
    return FakeGraderOut(
        delay_seconds=found.delay_seconds,
        flag_percent=found.flag_percent,
        invalid_percent=found.invalid_percent,
        usage_limit_until=found.usage_limit_until,
    )
