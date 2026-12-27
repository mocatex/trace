"""The fake grader's options: its part of Settings > AI provider, shown only while TRACE runs
with the fake grader (`TRACE_GRADER_BACKEND=fake`, for development and trying things out). The
grader reads them at every answer, so a change takes effect in a running run. Not in the audit
log: they change no exam.
"""

from dataclasses import replace
from datetime import timedelta
from typing import Final

from sqlalchemy.orm import Session

from trace_app.db.base import utc_now
from trace_app.llm.fake import FakeSettings
from trace_app.services import ai

USAGE_LIMIT: Final[timedelta] = timedelta(minutes=1)
"""How long "Hit the usage limit now" lasts: the run pauses and goes on by itself after it."""


def get_fake_grader(session: Session) -> FakeSettings:
    return FakeSettings.of(ai.get_settings(session, "fake").options)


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
    """For a minute every call hits the usage limit: a running run pauses, then goes on."""
    return _store(
        session, replace(get_fake_grader(session), usage_limit_until=utc_now() + USAGE_LIMIT)
    )


def _store(session: Session, settings: FakeSettings) -> FakeSettings:
    ai.set_options(session, "fake", settings.json())
    return settings
