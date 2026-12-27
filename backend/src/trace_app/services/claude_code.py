"""What the teacher chose for Claude Code: the model and effort for grading and for preparing
exercises (spec §4.1), and whether a run may go on with paid extra usage.

On first use TRACE takes the newest Opus for grading and the newest Sonnet for preparing, as
Claude Code lists them for the logged-in account, and keeps them until the teacher changes
them: a newer model never takes over by itself, so the grades of one term aren't made by
different models unnoticed (decided with the teacher, 27.12.2026). Not in the audit log: no
exam changes; every AI call stores the model that answered it.
"""

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Final, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.setting import Setting
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.llm.backend import GraderUnavailableError, ModelOption
from trace_app.llm.claude_cli import ClaudeCli, ClaudeCliStatus, ModelList, newest
from trace_app.llm.claude_code import (
    CliChoice,
    CliReport,
    UsageWindow,
    check_connection,
    version_problem,
)

logger: logging.Logger = logging.getLogger(name=__name__)

KEY: Final[str] = "claude_code"
REPORT_KEY: Final[str] = "claude_code_report"
EXPIRY_WARNING: Final[timedelta] = timedelta(days=30)
"""Warn this long before Claude Code's login expires (build plan M8 step 2)."""
GRADING_FAMILY: Final[str] = "opus"
PREPARING_FAMILY: Final[str] = "sonnet"
EFFORT: Final[str] = "high"


@dataclass(frozen=True)
class ModelSetting:
    model: str
    """The exact model, e.g. "claude-opus-5-6"."""
    effort: str | None
    """None for a model without effort levels."""


@dataclass(frozen=True)
class ClaudeCodeSettings:
    grading: ModelSetting
    preparing: ModelSetting
    """For the AI import of exercises and drafting rubrics (M8 step 5)."""
    allow_extra_usage: bool = False
    """Go on with paid extra usage once the subscription's usage window is full. Off: the run
    pauses until the window resets (decided with the teacher, 27.12.2026)."""
    listed_from: Literal["account", "built_in"] = "account"
    """Where the models were chosen from. "built_in": Claude Code's built-in list, all a token
    login can see; replaced by the newest of the account's own list once it can be read (the
    web login, M8 step 2b)."""


def get_settings(session: Session) -> ClaudeCodeSettings | None:
    """None until Claude Code was first used."""
    row: Setting | None = _row(session)
    return _from_json(row.value) if row is not None else None


def grading_choice(sessions: sessionmaker[Session], cli: ClaudeCli) -> CliChoice:
    """For the grader, at every answer. On first use it asks Claude Code for its models: that
    takes a few seconds, so it happens outside any transaction (build plan §3.5)."""
    with sessions() as session:
        settings: ClaudeCodeSettings | None = get_settings(session)
    if settings is None:
        first: ClaudeCodeSettings = first_settings(cli.models())
        with sessions() as session:
            settings = get_settings(session)  # another answer may have stored it meanwhile
            if settings is None:
                settings = _store(session, first)
                session.commit()
                logger.info(
                    "Claude Code grades with %s and prepares with %s",
                    first.grading.model,
                    first.preparing.model,
                )
    return CliChoice(
        model=settings.grading.model,
        effort=settings.grading.effort,
        allow_extra_usage=settings.allow_extra_usage,
    )


def first_settings(listing: ModelList) -> ClaudeCodeSettings:
    """The newest Opus for grading and the newest Sonnet for preparing, effort high, from the
    account's list, or with a token from Claude Code's built-in one. GraderUnavailableError
    without a login."""
    if listing.source == "none":
        raise GraderUnavailableError(
            "Claude Code isn't logged in, so it can't tell which models your account offers"
        )
    grading: ModelOption | None = newest(listing.models, GRADING_FAMILY)
    preparing: ModelOption | None = newest(listing.models, PREPARING_FAMILY)
    if grading is None or preparing is None:
        raise GraderUnavailableError("Claude Code offers no Opus or no Sonnet model")
    return ClaudeCodeSettings(
        grading=_setting(grading), preparing=_setting(preparing), listed_from=listing.source
    )


def _setting(option: ModelOption) -> ModelSetting:
    return ModelSetting(model=option.id, effort=EFFORT if EFFORT in option.efforts else None)


def _row(session: Session) -> Setting | None:
    return session.scalar(select(Setting).where(Setting.key == KEY))


def _store(session: Session, settings: ClaudeCodeSettings) -> ClaudeCodeSettings:
    value: JSONObject = {
        "grading": _model_json(settings.grading),
        "preparing": _model_json(settings.preparing),
        "allow_extra_usage": settings.allow_extra_usage,
        "listed_from": settings.listed_from,
    }
    row: Setting | None = _row(session)
    if row is None:
        session.add(instance=Setting(key=KEY, value=value))
    else:
        row.value = value
    session.flush()
    return settings


def _model_json(setting: ModelSetting) -> JSONObject:
    return {"model": setting.model, "effort": setting.effort}


def _from_json(value: JSONObject) -> ClaudeCodeSettings | None:
    grading: ModelSetting | None = _model_of(value.get("grading"))
    preparing: ModelSetting | None = _model_of(value.get("preparing"))
    if grading is None or preparing is None:
        return None  # unreadable: chosen again, as on first use
    return ClaudeCodeSettings(
        grading=grading,
        preparing=preparing,
        allow_extra_usage=value.get("allow_extra_usage") is True,
        listed_from="built_in" if value.get("listed_from") == "built_in" else "account",
    )


def _model_of(value: JSONValue) -> ModelSetting | None:
    if not isinstance(value, dict) or not isinstance(value.get("model"), str):
        return None
    effort: JSONValue = value.get("effort")
    return ModelSetting(
        model=str(value["model"]), effort=effort if isinstance(effort, str) else None
    )


# --- What Claude Code last reported (spec §7.5) -------------------------------------------------


def get_report(session: Session) -> CliReport | None:
    """What the last call told about the connection; None before the first call."""
    row: Setting | None = session.scalar(select(Setting).where(Setting.key == REPORT_KEY))
    return _report_of(row.value) if row is not None else None


def store_report(sessions: sessionmaker[Session], report: CliReport) -> None:
    """After every grading call and every check, in a short session of its own. A report
    without an expiry date (a call stopped at the usage limit ends before Claude Code tells
    it) keeps the date known before, unless the call failed."""
    with sessions() as session:
        before: CliReport | None = get_report(session)
        if before is not None and report.credential_expires_at is None and report.problem is None:
            report = replace(report, credential_expires_at=before.credential_expires_at)
        row: Setting | None = session.scalar(select(Setting).where(Setting.key == REPORT_KEY))
        if row is None:
            session.add(instance=Setting(key=REPORT_KEY, value=_report_json(report)))
        else:
            row.value = _report_json(report)
        session.commit()


def check(sessions: sessionmaker[Session], cli: ClaudeCli, now: datetime) -> CliReport:
    """ "Check connection" in Settings: one tiny call with the grading model (picked first, if
    this is Claude Code's first use). Takes a few seconds: no transaction is open meanwhile."""
    problem: str | None = version_problem(cli.status())
    report: CliReport
    if problem is not None:
        report = CliReport(checked_at=now, problem=problem)
    else:
        try:
            choice: CliChoice = grading_choice(sessions, cli)
        except GraderUnavailableError as error:
            report = CliReport(checked_at=now, problem=str(error))
        else:
            report = check_connection(cli, choice, now)
    store_report(sessions, report)
    return report


ClaudeCodeIssueKind = Literal[
    "missing", "wrong_version", "not_logged_in", "failed", "expired", "expires_soon"
]


@dataclass(frozen=True)
class ClaudeCodeIssue:
    """The most important thing to fix about Claude Code, for the sidebar and Settings."""

    kind: ClaudeCodeIssueKind
    severity: Literal["error", "warning"]
    message: str | None = None
    """For "failed": what the last call reported."""
    expires_at: datetime | None = None
    """For "expired" and "expires_soon"."""


def issue(
    status: ClaudeCliStatus, report: CliReport | None, now: datetime
) -> ClaudeCodeIssue | None:
    """None when nothing needs the teacher. A failed call outranks the login's expiry; a
    report only changes with the next call (a grading call or "Check connection")."""
    if status.version is None:
        return ClaudeCodeIssue(kind="missing", severity="error")
    if status.version != status.expected_version:
        return ClaudeCodeIssue(kind="wrong_version", severity="error")
    if not status.logged_in:
        return ClaudeCodeIssue(kind="not_logged_in", severity="error")
    if report is not None and report.problem is not None:
        return ClaudeCodeIssue(kind="failed", severity="error", message=report.problem)
    # A call tells it for any login; `claude auth status` only for a stored /login.
    expires: datetime | None = (
        report.credential_expires_at if report is not None else None
    ) or status.login_expires_at
    if expires is not None and expires <= now:
        return ClaudeCodeIssue(kind="expired", severity="error", expires_at=expires)
    if expires is not None and expires - now <= EXPIRY_WARNING:
        return ClaudeCodeIssue(kind="expires_soon", severity="warning", expires_at=expires)
    return None


def _report_json(report: CliReport) -> JSONObject:
    return {
        "checked_at": report.checked_at.isoformat(),
        "problem": report.problem,
        "credential_expires_at": _iso(report.credential_expires_at),
        "five_hour": _window_json(report.five_hour),
        "seven_day": _window_json(report.seven_day),
        "using_extra_usage": report.using_extra_usage,
    }


def _window_json(window: UsageWindow | None) -> JSONValue:
    if window is None:
        return None
    return {"used": window.used, "resets_at": _iso(window.resets_at)}


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


def _report_of(value: JSONObject) -> CliReport | None:
    checked_at: datetime | None = _moment(value.get("checked_at"))
    if checked_at is None:
        return None  # unreadable: as if no call had reported yet
    problem: JSONValue = value.get("problem")
    return CliReport(
        checked_at=checked_at,
        problem=problem if isinstance(problem, str) else None,
        credential_expires_at=_moment(value.get("credential_expires_at")),
        five_hour=_window_of(value.get("five_hour")),
        seven_day=_window_of(value.get("seven_day")),
        using_extra_usage=value.get("using_extra_usage") is True,
    )


def _window_of(value: JSONValue) -> UsageWindow | None:
    if not isinstance(value, dict) or not isinstance(value.get("used"), int | float):
        return None
    used: JSONValue = value["used"]
    assert isinstance(used, int | float)
    return UsageWindow(used=float(used), resets_at=_moment(value.get("resets_at")))


def _moment(value: JSONValue) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment: datetime = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)
