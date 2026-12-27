"""The AI provider's settings (services.ai), with Claude Code as the provider: which models it
picks and when, what its calls report, the login from TRACE's web page."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session, sessionmaker

from tests.fake_claude import LOGIN_EXPIRES, FakeClaude
from trace_app.llm.backend import GraderUnavailableError
from trace_app.llm.claude_code_provider import ClaudeCodeProvider
from trace_app.llm.provider import ConnectionReport, ModelChoice, ProviderSettings, UsageWindow
from trace_app.services import ai
from trace_app.services.errors import ConflictError
from trace_app.storage.data_dir import DataDir

NOW: datetime = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
OPUS_5_6 = ModelChoice(model="claude-opus-5-6", effort="medium")
SONNET_5_6 = ModelChoice(model="claude-sonnet-5-6", effort="xhigh")
OPUS_5_5 = ModelChoice(model="claude-opus-5-5", effort="medium")
SONNET_5_5 = ModelChoice(model="claude-sonnet-5-5", effort="xhigh")


def stored(session: Session) -> ProviderSettings:
    """As stored now; the test's session then ends its transaction, so TRACE can write."""
    session.expire_all()
    found: ProviderSettings = ai.get_settings(session, "claude_code")
    session.rollback()
    return found


# --- Which models, and when ----------------------------------------------------------------------


def test_first_use_takes_the_newest_opus_and_sonnet(
    sessions: sessionmaker[Session], session: Session, data_dir: DataDir
) -> None:
    claude = FakeClaude(stored=True, data_dir=data_dir)

    settings: ProviderSettings = ai.settings_for_use(sessions, claude.provider())

    assert settings == ProviderSettings(
        grading=OPUS_5_6, preparing=SONNET_5_6, listed_from="account"
    )
    assert stored(session) == settings
    assert claude.lock_free == [True]  # listed outside any transaction


def test_the_choice_stays_when_a_newer_model_comes(
    sessions: sessionmaker[Session], data_dir: DataDir
) -> None:
    claude = FakeClaude(stored=True, data_dir=data_dir)
    provider: ClaudeCodeProvider = claude.provider()
    ai.settings_for_use(sessions, provider)
    claude.add_model("claude-opus-5-7", "Opus 5.7")

    settings: ProviderSettings = ai.settings_for_use(sessions, provider)

    assert settings.grading == OPUS_5_6
    assert len(claude.lock_free) == 1  # asked only the first time


def test_not_logged_in_chooses_nothing(sessions: sessionmaker[Session], session: Session) -> None:
    with pytest.raises(GraderUnavailableError, match="isn't logged in"):
        ai.settings_for_use(sessions, FakeClaude().provider())

    assert stored(session) == ProviderSettings()  # Opus 5.5 would be a wrong "newest"


def test_with_the_token_the_built_in_list_is_used_and_noted(
    sessions: sessionmaker[Session],
) -> None:
    settings: ProviderSettings = ai.settings_for_use(sessions, FakeClaude(token=True).provider())

    # All a token can see; Opus 5.6 works with it as well.
    assert settings == ProviderSettings(
        grading=OPUS_5_5, preparing=SONNET_5_5, listed_from="built_in"
    )


def test_after_the_web_login_the_accounts_newest_models_are_picked(
    sessions: sessionmaker[Session], session: Session
) -> None:
    claude = FakeClaude(token=True)
    provider: ClaudeCodeProvider = claude.provider()
    ai.settings_for_use(sessions, provider)

    ai.start_login(provider, now=NOW)
    ai.finish_login(sessions, provider, "good-code#state")

    assert stored(session) == ProviderSettings(
        grading=OPUS_5_6, preparing=SONNET_5_6, listed_from="account"
    )
    assert provider.connection(stored(session)).credentials == "login"  # the token is hidden


def test_a_code_that_isnt_accepted(sessions: sessionmaker[Session], session: Session) -> None:
    claude = FakeClaude(token=True)
    provider: ClaudeCodeProvider = claude.provider()
    ai.settings_for_use(sessions, provider)
    ai.start_login(provider, now=NOW)

    with pytest.raises(ConflictError, match="wasn't accepted") as refused:
        ai.finish_login(sessions, provider, "wrong#code")

    assert refused.value.code == "login_failed"
    assert stored(session).listed_from == "built_in"


def test_logging_out_keeps_the_models(sessions: sessionmaker[Session], session: Session) -> None:
    claude = FakeClaude(stored=True, token=True)
    provider: ClaudeCodeProvider = claude.provider()
    ai.settings_for_use(sessions, provider)

    ai.logout(provider)

    assert provider.connection(stored(session)).credentials == "token"
    assert stored(session).grading == OPUS_5_6  # works with the token too
    assert ai.settings_for_use(sessions, provider).grading == OPUS_5_6


def test_options_keep_the_models(sessions: sessionmaker[Session], session: Session) -> None:
    ai.settings_for_use(sessions, FakeClaude(stored=True).provider())

    ai.set_options(session, "claude_code", {"allow_extra_usage": True})

    assert stored(session) == ProviderSettings(
        grading=OPUS_5_6,
        preparing=SONNET_5_6,
        listed_from="account",
        options={"allow_extra_usage": True},
    )


# --- The teacher's choice ------------------------------------------------------------------------


def test_the_teacher_chooses_a_model_and_effort(
    sessions: sessionmaker[Session], session: Session
) -> None:
    provider: ClaudeCodeProvider = FakeClaude(stored=True).provider()
    ai.settings_for_use(sessions, provider)

    ai.choose_model(sessions, provider, "grading", "claude-fable-5-2", "xhigh")

    assert stored(session).grading == ModelChoice(
        model="claude-fable-5-2", effort="xhigh", by_teacher=True
    )
    assert stored(session).preparing == SONNET_5_6  # the other task stays


def test_a_model_without_effort_levels(sessions: sessionmaker[Session], session: Session) -> None:
    provider: ClaudeCodeProvider = FakeClaude(stored=True).provider()

    with pytest.raises(ConflictError, match="none") as refused:
        ai.choose_model(sessions, provider, "preparing", "claude-haiku-4-5-20251001", "high")
    ai.choose_model(sessions, provider, "preparing", "claude-haiku-4-5-20251001", None)

    assert refused.value.code == "effort_not_offered"
    assert stored(session).preparing == ModelChoice(
        model="claude-haiku-4-5-20251001", effort=None, by_teacher=True
    )


@pytest.mark.parametrize(
    ("model", "effort", "code"),
    [
        ("claude-opus-9", "high", "model_not_offered"),
        ("claude-opus-5-6", None, "effort_not_offered"),
        ("claude-opus-4-6", "xhigh", "effort_not_offered"),  # it has low, medium, high, max
    ],
)
def test_what_the_provider_doesnt_offer_is_refused(
    sessions: sessionmaker[Session], model: str, effort: str | None, code: str
) -> None:
    with pytest.raises(ConflictError) as refused:
        ai.choose_model(sessions, FakeClaude(stored=True).provider(), "grading", model, effort)

    assert refused.value.code == code


def test_nothing_can_be_chosen_without_a_login(sessions: sessionmaker[Session]) -> None:
    with pytest.raises(ConflictError, match="Not logged in") as refused:
        ai.choose_model(sessions, FakeClaude().provider(), "grading", "claude-opus-5-5", "high")

    assert refused.value.code == "models_unavailable"


def test_the_kept_model_stays_choosable_with_the_built_in_list(
    sessions: sessionmaker[Session], session: Session
) -> None:
    claude = FakeClaude(stored=True, token=True)
    provider: ClaudeCodeProvider = claude.provider()
    ai.settings_for_use(sessions, provider)
    ai.logout(provider)  # the token's built-in list has no Opus 5.6

    ai.choose_model(sessions, provider, "grading", "claude-opus-5-6", "max")

    assert stored(session).grading == ModelChoice(
        model="claude-opus-5-6", effort="max", by_teacher=True
    )
    with pytest.raises(ConflictError):
        ai.choose_model(sessions, provider, "preparing", "claude-opus-5-6", "max")  # not kept


def test_logging_in_keeps_the_teachers_choice(
    sessions: sessionmaker[Session], session: Session
) -> None:
    provider: ClaudeCodeProvider = FakeClaude(token=True).provider()
    ai.settings_for_use(sessions, provider)  # Opus 5.5 and Sonnet 5.5, from the built-in list
    ai.choose_model(sessions, provider, "grading", "claude-sonnet-5-5", "medium")

    ai.start_login(provider, now=NOW)
    ai.finish_login(sessions, provider, "good-code#state")

    assert stored(session) == ProviderSettings(
        grading=ModelChoice(model="claude-sonnet-5-5", effort="medium", by_teacher=True),
        preparing=SONNET_5_6,  # TRACE's own pick is picked again from the account's list
        listed_from="account",
    )


def test_the_list_names_newer_models(sessions: sessionmaker[Session]) -> None:
    claude = FakeClaude(stored=True)
    provider: ClaudeCodeProvider = claude.provider()
    ai.settings_for_use(sessions, provider)
    assert ai.list_models(sessions, provider).newer == {}
    claude.add_model("claude-opus-5-7", "Opus 5.7")

    found: ai.Models = ai.list_models(sessions, provider)

    assert {task: option.id for task, option in found.newer.items()} == {
        "grading": "claude-opus-5-7"
    }
    assert found.listing.source == "account"


def test_the_list_without_claude_code(sessions: sessionmaker[Session]) -> None:
    with pytest.raises(ConflictError) as refused:
        ai.list_models(sessions, ClaudeCodeProvider(None))

    assert refused.value.code == "models_unavailable"


# --- What the calls report ----------------------------------------------------------------------


def test_the_check_chooses_the_models_first(
    sessions: sessionmaker[Session], session: Session, data_dir: DataDir
) -> None:
    claude = FakeClaude(stored=True, data_dir=data_dir)

    report: ConnectionReport = ai.check(sessions, claude.provider(), now=NOW)

    assert report.problem is None
    assert report.credential_expires_at == LOGIN_EXPIRES
    assert ai.get_report(session, "claude_code") == report
    assert stored(session).grading == OPUS_5_6
    [call] = claude.calls
    assert call[call.index("--model") + 1] == "claude-opus-5-6"
    assert claude.lock_free == [True, True]  # listing and the call: outside any transaction


def test_the_check_without_a_login(sessions: sessionmaker[Session], session: Session) -> None:
    claude = FakeClaude()

    ai.check(sessions, claude.provider(), now=NOW)

    report: ConnectionReport | None = ai.get_report(session, "claude_code")
    assert report is not None
    assert report.problem == (
        "Claude Code isn't logged in, so it can't tell which models your account offers"
    )
    assert claude.calls == []


def test_the_check_with_the_wrong_version(
    sessions: sessionmaker[Session], data_dir: DataDir
) -> None:
    claude = FakeClaude(stored=True, version="2.1.300", data_dir=data_dir)

    report: ConnectionReport = ai.check(sessions, claude.provider(), now=NOW)

    assert report.problem is not None
    assert "2.1.300 is installed" in report.problem
    assert claude.lock_free == []  # neither listed nor called


def test_the_check_outside_traces_container(sessions: sessionmaker[Session]) -> None:
    report: ConnectionReport = ai.check(sessions, ClaudeCodeProvider(None), now=NOW)

    assert report.problem == "Claude Code runs only in TRACE's Docker container"


def test_a_report_is_stored_as_it_came(sessions: sessionmaker[Session], session: Session) -> None:
    report = ConnectionReport(
        checked_at=NOW,
        credential_expires_at=LOGIN_EXPIRES,
        five_hour=UsageWindow(used=0.37, resets_at=NOW),
        seven_day=UsageWindow(used=1.02, resets_at=None),
        using_extra_usage=True,
    )

    ai.store_report(sessions, "claude_code", report)

    assert ai.get_report(session, "claude_code") == report


def test_a_call_stopped_before_its_end_keeps_the_known_expiry(
    sessions: sessionmaker[Session], session: Session
) -> None:
    first = ConnectionReport(checked_at=NOW, credential_expires_at=LOGIN_EXPIRES)
    ai.store_report(sessions, "claude_code", first)
    later = ConnectionReport(checked_at=NOW, five_hour=UsageWindow(used=1.0, resets_at=NOW))

    ai.store_report(sessions, "claude_code", later)

    found: ConnectionReport | None = ai.get_report(session, "claude_code")
    assert found is not None
    assert found.credential_expires_at == LOGIN_EXPIRES
    assert found.five_hour == later.five_hour


def test_a_failed_call_replaces_the_last_report(
    sessions: sessionmaker[Session], session: Session
) -> None:
    first = ConnectionReport(checked_at=NOW, credential_expires_at=LOGIN_EXPIRES)
    ai.store_report(sessions, "claude_code", first)
    failed = ConnectionReport(checked_at=NOW, problem="Not logged in · Please run /login")

    ai.store_report(sessions, "claude_code", failed)

    assert ai.get_report(session, "claude_code") == failed
