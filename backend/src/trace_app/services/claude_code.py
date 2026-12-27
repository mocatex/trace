"""What the teacher chose for Claude Code: the model and effort for grading and for preparing
exercises (spec §4.1), and whether a run may go on with paid extra usage.

On first use TRACE takes the newest Opus for grading and the newest Sonnet for preparing, as
Claude Code lists them for the logged-in account, and keeps them until the teacher changes
them: a newer model never takes over by itself, so the grades of one term aren't made by
different models unnoticed (decided with the teacher, 27.12.2026). Not in the audit log: no
exam changes; every AI call stores the model that answered it.
"""

import logging
from dataclasses import dataclass
from typing import Final

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.setting import Setting
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.llm.backend import GraderUnavailableError, ModelOption
from trace_app.llm.claude_cli import ClaudeCli, ModelList, newest
from trace_app.llm.claude_code import CliChoice

logger: logging.Logger = logging.getLogger(name=__name__)

KEY: Final[str] = "claude_code"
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
    """The newest Opus for grading and the newest Sonnet for preparing, effort high.
    GraderUnavailableError without a login: the list would hold only Claude Code's short
    names, not every model the account may use."""
    if not listing.signed_in:
        raise GraderUnavailableError(
            "Claude Code isn't logged in, so it can't tell which models your account offers"
        )
    grading: ModelOption | None = newest(listing.models, GRADING_FAMILY)
    preparing: ModelOption | None = newest(listing.models, PREPARING_FAMILY)
    if grading is None or preparing is None:
        raise GraderUnavailableError("Claude Code offers no Opus or no Sonnet model")
    return ClaudeCodeSettings(grading=_setting(grading), preparing=_setting(preparing))


def _setting(option: ModelOption) -> ModelSetting:
    return ModelSetting(model=option.id, effort=EFFORT if EFFORT in option.efforts else None)


def _row(session: Session) -> Setting | None:
    return session.scalar(select(Setting).where(Setting.key == KEY))


def _store(session: Session, settings: ClaudeCodeSettings) -> ClaudeCodeSettings:
    value: JSONObject = {
        "grading": _model_json(settings.grading),
        "preparing": _model_json(settings.preparing),
        "allow_extra_usage": settings.allow_extra_usage,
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
    )


def _model_of(value: JSONValue) -> ModelSetting | None:
    if not isinstance(value, dict) or not isinstance(value.get("model"), str):
        return None
    effort: JSONValue = value.get("effort")
    return ModelSetting(
        model=str(value["model"]), effort=effort if isinstance(effort, str) else None
    )
