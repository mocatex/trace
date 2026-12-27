"""The AI provider's settings and state (Settings > AI provider; spec §7.5, build plan M8
step 2b): per provider the chosen models and its own options, what its last call reported,
what to fix about it, and its login from TRACE's web page.

Stored per provider in `setting`: "ai.<provider>" (`ProviderSettings`) and
"ai.<provider>.report" (the last `ConnectionReport`, written after every call). Not in the
audit log: no exam changes; every AI call stores the model that answered it.
"""

import logging
from dataclasses import replace
from datetime import UTC, datetime
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.setting import Setting
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.llm.backend import GraderError, GraderUnavailableError
from trace_app.llm.provider import (
    Connection,
    ConnectionReport,
    LoginAttempt,
    LoginError,
    LoginFlow,
    ModelChoice,
    ModelList,
    Provider,
    ProviderId,
    ProviderIssue,
    ProviderSettings,
    Task,
    UsageWindow,
)
from trace_app.services.errors import ConflictError

logger: logging.Logger = logging.getLogger(name=__name__)

TASKS: Final[tuple[Task, ...]] = ("grading", "preparing")
"""Every task a model is chosen for."""


def _key(provider_id: ProviderId) -> str:
    return f"ai.{provider_id}"


def _report_key(provider_id: ProviderId) -> str:
    return f"ai.{provider_id}.report"


# --- What the teacher chose ----------------------------------------------------------------------


def get_settings(session: Session, provider_id: ProviderId) -> ProviderSettings:
    row: Setting | None = _row(session, _key(provider_id))
    return _settings_of(row.value) if row is not None else ProviderSettings()


def set_options(session: Session, provider_id: ProviderId, options: JSONObject) -> ProviderSettings:
    """The provider's own options, in its own shape (e.g. `ClaudeCodeOptions.json()`)."""
    settings: ProviderSettings = _store(
        session, provider_id, replace(get_settings(session, provider_id), options=options)
    )
    session.commit()
    return settings


def settings_for_use(sessions: sessionmaker[Session], provider: Provider) -> ProviderSettings:
    """The provider's settings with a model for every task, read at every answer. On first
    use the provider picks its defaults (Claude Code: the newest Opus and Sonnet); choices
    picked from a built-in list are picked again from the account's own list once the
    provider can read it (Claude Code after the web login). Asking the provider for its models
    takes a few seconds, so no transaction is open meanwhile (build plan §3.5).
    GraderUnavailableError if no model can be chosen."""
    with sessions() as session:
        settings: ProviderSettings = get_settings(session, provider.id)
    if not _choice_due(provider, settings):
        return settings
    try:
        listing: ModelList = provider.models()
        chosen: dict[Task, ModelChoice] = {
            task: provider.default_choice(listing, task) for task in TASKS
        }
    except GraderUnavailableError:
        if _complete(settings):
            return settings  # picking again can wait; the chosen models still work
        raise
    if _complete(settings) and listing.source != "account":
        return settings  # still only a built-in list
    with sessions() as session:
        current: ProviderSettings = get_settings(session, provider.id)
        if not _choice_due(provider, current):
            return current  # another answer chose meanwhile
        updated: ProviderSettings = replace(
            current,
            grading=chosen["grading"],
            preparing=chosen["preparing"],
            listed_from="built_in" if listing.source == "built_in" else "account",
        )
        _store(session, provider.id, updated)
        session.commit()
    logger.info(
        "%s grades with %s and prepares with %s",
        provider.id,
        updated.grading.model if updated.grading else None,
        updated.preparing.model if updated.preparing else None,
    )
    return updated


def _complete(settings: ProviderSettings) -> bool:
    return all(settings.choice(task) is not None for task in TASKS)


def _choice_due(provider: Provider, settings: ProviderSettings) -> bool:
    if not _complete(settings):
        return True
    return settings.listed_from == "built_in" and provider.connection(settings).account_models


def _row(session: Session, key: str) -> Setting | None:
    return session.scalar(select(Setting).where(Setting.key == key))


def _store(
    session: Session, provider_id: ProviderId, settings: ProviderSettings
) -> ProviderSettings:
    value: JSONObject = {
        "grading": _choice_json(settings.grading),
        "preparing": _choice_json(settings.preparing),
        "listed_from": settings.listed_from,
        "options": settings.options,
    }
    row: Setting | None = _row(session, _key(provider_id))
    if row is None:
        session.add(instance=Setting(key=_key(provider_id), value=value))
    else:
        row.value = value
    session.flush()
    return settings


def _choice_json(choice: ModelChoice | None) -> JSONValue:
    return {"model": choice.model, "effort": choice.effort} if choice is not None else None


def _settings_of(value: JSONObject) -> ProviderSettings:
    listed_from: JSONValue = value.get("listed_from")
    options: JSONValue = value.get("options")
    return ProviderSettings(
        grading=_choice_of(value.get("grading")),
        preparing=_choice_of(value.get("preparing")),
        listed_from="built_in"
        if listed_from == "built_in"
        else "account"
        if listed_from == "account"
        else None,
        options=options if isinstance(options, dict) else {},
    )


def _choice_of(value: JSONValue) -> ModelChoice | None:
    if not isinstance(value, dict) or not isinstance(value.get("model"), str):
        return None  # unreadable: chosen again, as on first use
    effort: JSONValue = value.get("effort")
    return ModelChoice(
        model=str(value["model"]), effort=effort if isinstance(effort, str) else None
    )


# --- What the last call reported (spec §7.5) -----------------------------------------------------


def get_report(session: Session, provider_id: ProviderId) -> ConnectionReport | None:
    """None before the first call."""
    row: Setting | None = _row(session, _report_key(provider_id))
    return _report_of(row.value) if row is not None else None


def store_report(
    sessions: sessionmaker[Session], provider_id: ProviderId, report: ConnectionReport
) -> None:
    """After every grading call and every check, in a short session of its own. A report
    without an expiry date (a call stopped at the usage limit ends before Claude Code tells
    it) keeps the date known before, unless the call failed."""
    with sessions() as session:
        before: ConnectionReport | None = get_report(session, provider_id)
        if before is not None and report.credential_expires_at is None and report.problem is None:
            report = replace(report, credential_expires_at=before.credential_expires_at)
        row: Setting | None = _row(session, _report_key(provider_id))
        if row is None:
            session.add(instance=Setting(key=_report_key(provider_id), value=_report_json(report)))
        else:
            row.value = _report_json(report)
        session.commit()


def check(sessions: sessionmaker[Session], provider: Provider, now: datetime) -> ConnectionReport:
    """ "Check connection": one tiny call with the grading model (picked first, on first
    use). Takes a few seconds: no transaction is open meanwhile."""
    with sessions() as session:
        settings: ProviderSettings = get_settings(session, provider.id)
    report: ConnectionReport | None = None
    if provider.connection(settings).trouble is None:  # else the provider says what's wrong
        try:
            settings = settings_for_use(sessions, provider)
        except GraderUnavailableError as error:
            report = ConnectionReport(checked_at=now, problem=str(error))
    if report is None:
        report = provider.check(settings, now)
    store_report(sessions, provider.id, report)
    return report


def issue(
    connection: Connection, report: ConnectionReport | None, now: datetime
) -> ProviderIssue | None:
    """The most important thing to fix; None when nothing needs the teacher. A failed call
    outranks the credentials' expiry; a report changes only with the next call."""
    if connection.trouble is not None:
        return ProviderIssue(kind=connection.trouble, severity="error")
    if connection.credentials == "none":
        return ProviderIssue(kind="not_logged_in", severity="error")
    if report is not None and report.problem is not None:
        return ProviderIssue(kind="failed", severity="error", message=report.problem)
    # A login's expiry may also come with a call; a token's only from the teacher.
    expires: datetime | None = connection.expires_at or (
        report.credential_expires_at
        if report is not None and connection.credentials == "login"
        else None
    )
    if expires is not None and expires <= now:
        return ProviderIssue(kind="expired", severity="error", expires_at=expires)
    if expires is not None and expires - now <= connection.warn_before:
        return ProviderIssue(kind="expires_soon", severity="warning", expires_at=expires)
    return None


def _report_json(report: ConnectionReport) -> JSONObject:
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


def _report_of(value: JSONObject) -> ConnectionReport | None:
    checked_at: datetime | None = _moment(value.get("checked_at"))
    if checked_at is None:
        return None  # unreadable: as if no call had reported yet
    problem: JSONValue = value.get("problem")
    return ConnectionReport(
        checked_at=checked_at,
        problem=problem if isinstance(problem, str) else None,
        credential_expires_at=_moment(value.get("credential_expires_at")),
        five_hour=_window_of(value.get("five_hour")),
        seven_day=_window_of(value.get("seven_day")),
        using_extra_usage=value.get("using_extra_usage") is True,
    )


def _window_of(value: JSONValue) -> UsageWindow | None:
    if not isinstance(value, dict):
        return None
    used: JSONValue = value.get("used")
    if not isinstance(used, int | float) or isinstance(used, bool):
        return None
    return UsageWindow(used=float(used), resets_at=_moment(value.get("resets_at")))


def _moment(value: JSONValue) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment: datetime = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


# --- The login from TRACE's web page --------------------------------------------------------------


def start_login(provider: Provider, now: datetime) -> LoginAttempt:
    """A new attempt (ending the one before): the link to log in with. 409 `login_failed` if
    the provider gives none."""
    try:
        return _login(provider).start(now)
    except LoginError as error:
        raise ConflictError(code="login_failed", message=str(error)) from error


def finish_login(sessions: sessionmaker[Session], provider: Provider, code: str) -> None:
    """Hands over the pasted code; then models picked from a built-in list are picked again
    from the account's own. 409 `login_failed` with the provider's words if the code isn't
    accepted (the attempt is over: start again)."""
    try:
        _login(provider).finish(code)
    except LoginError as error:
        raise ConflictError(code="login_failed", message=str(error)) from error
    try:
        settings_for_use(sessions, provider)
    except GraderUnavailableError as error:
        logger.warning("Logged in, but no models could be chosen: %s", error)


def cancel_login(provider: Provider) -> None:
    _login(provider).cancel()


def logout(provider: Provider) -> None:
    """The stored login ends; the token from .env (if any) is used again, with the models
    chosen before (they work with the token too). 409 `logout_failed`."""
    try:
        _login(provider).logout()
    except GraderError as error:
        raise ConflictError(code="logout_failed", message=str(error)) from error


def _login(provider: Provider) -> LoginFlow:
    if provider.login is None:
        raise ConflictError(code="no_login", message="This AI provider has no login in TRACE")
    return provider.login
