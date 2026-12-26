"""The fake grader's settings: the "Fake grader" card on the Settings page, shown only while
TRACE runs with the fake grader (`TRACE_GRADER_BACKEND=fake`, for development and trying
things out). The grader reads them at every answer, so a change takes effect in a running run.
Not in the audit log: they change no exam.
"""

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.base import utc_now
from trace_app.db.models.setting import Setting
from trace_app.domain.json import JSONObject
from trace_app.llm.fake import FakeSettings

KEY: Final[str] = "fake_grader"
DEFAULTS: Final[FakeSettings] = FakeSettings(delay_seconds=1.0)
"""1 s per answer, so a run can be watched; 10 % flags, 5 % broken results."""
USAGE_LIMIT: Final[timedelta] = timedelta(minutes=1)
"""How long "Hit the usage limit now" lasts: the run pauses and goes on by itself after it."""


def get_fake_grader(session: Session) -> FakeSettings:
    row: Setting | None = _row(session)
    if row is None:
        return DEFAULTS
    value: JSONObject = row.value
    until = value.get("usage_limit_until")
    return FakeSettings(
        delay_seconds=float(str(value.get("delay_seconds", DEFAULTS.delay_seconds))),
        flag_percent=int(str(value.get("flag_percent", DEFAULTS.flag_percent))),
        invalid_percent=int(str(value.get("invalid_percent", DEFAULTS.invalid_percent))),
        usage_limit_until=datetime.fromisoformat(until) if isinstance(until, str) else None,
    )


def read_fake_grader(sessions: sessionmaker[Session]) -> FakeSettings:
    """For the grader, at every answer: in a short session of its own."""
    with sessions() as session:
        return get_fake_grader(session)


def set_fake_grader(
    session: Session, delay_seconds: float, flag_percent: int, invalid_percent: int
) -> FakeSettings:
    """A usage limit already hit stays until its time is up."""
    return _store(
        session,
        replace(
            get_fake_grader(session),
            delay_seconds=delay_seconds,
            flag_percent=flag_percent,
            invalid_percent=invalid_percent,
        ),
    )


def hit_usage_limit(session: Session) -> FakeSettings:
    """From now on for a minute, every call hits the usage limit: a running run pauses and
    goes on by itself afterwards."""
    return _store(
        session, replace(get_fake_grader(session), usage_limit_until=utc_now() + USAGE_LIMIT)
    )


def _store(session: Session, settings: FakeSettings) -> FakeSettings:
    value: JSONObject = {
        "delay_seconds": settings.delay_seconds,
        "flag_percent": settings.flag_percent,
        "invalid_percent": settings.invalid_percent,
        "usage_limit_until": settings.usage_limit_until.isoformat()
        if settings.usage_limit_until is not None
        else None,
    }
    row: Setting | None = _row(session)
    if row is None:
        session.add(instance=Setting(key=KEY, value=value))
    else:
        row.value = value
    session.commit()
    return settings


def _row(session: Session) -> Setting | None:
    return session.scalar(statement=select(Setting).where(Setting.key == KEY))
