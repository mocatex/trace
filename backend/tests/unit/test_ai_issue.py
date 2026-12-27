"""Which warning about the AI provider the sidebar and Settings show (spec §7.5), and how
Claude Code works out when its credentials run out."""

from datetime import UTC, date, datetime, timedelta

import pytest

from tests.fake_claude import LOGIN_EXPIRES, FakeClaude
from trace_app.llm.claude_code_provider import ClaudeCodeOptions, ClaudeCodeProvider
from trace_app.llm.provider import (
    Connection,
    ConnectionReport,
    IssueKind,
    ProviderIssue,
    ProviderSettings,
    Trouble,
)
from trace_app.services.ai import issue

NOW: datetime = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
FAILED = ConnectionReport(checked_at=NOW, problem="Not logged in · Please run /login")


def login(expires_in_days: float | None = None) -> Connection:
    return Connection(
        credentials="login",
        expires_at=NOW + timedelta(days=expires_in_days) if expires_in_days is not None else None,
        warn_before=timedelta(days=7),
    )


def test_nothing_to_fix() -> None:
    assert issue(login(8), None, NOW) is None
    assert issue(Connection(credentials="token"), None, NOW) is None  # no date known
    assert (
        issue(Connection(credentials="not_needed"), ConnectionReport(checked_at=NOW), NOW) is None
    )


@pytest.mark.parametrize(
    ("connection", "kind"),
    [
        (Connection(credentials="none", trouble="unavailable"), "unavailable"),
        (Connection(credentials="login", trouble="missing"), "missing"),
        (Connection(credentials="login", trouble="wrong_version"), "wrong_version"),
        (Connection(credentials="none"), "not_logged_in"),
    ],
)
def test_what_the_provider_says_comes_first(connection: Connection, kind: IssueKind) -> None:
    found: ProviderIssue | None = issue(connection, FAILED, NOW)

    assert found is not None
    assert (found.kind, found.severity) == (kind, "error")


def test_a_failed_call() -> None:
    assert issue(login(3), FAILED, NOW) == ProviderIssue(
        kind="failed", severity="error", message=FAILED.problem
    )


def test_warned_within_the_providers_period() -> None:
    assert issue(login(7), None, NOW) == ProviderIssue(
        kind="expires_soon", severity="warning", expires_at=NOW + timedelta(days=7)
    )


def test_expired() -> None:
    assert issue(login(-1), None, NOW) == ProviderIssue(
        kind="expired", severity="error", expires_at=NOW - timedelta(days=1)
    )


def test_a_logins_expiry_may_come_with_a_call() -> None:
    report = ConnectionReport(checked_at=NOW, credential_expires_at=NOW + timedelta(days=2))

    found: ProviderIssue | None = issue(login(), report, NOW)

    assert found is not None
    assert found.kind == "expires_soon"


def test_a_tokens_expiry_never_comes_from_an_old_logins_report() -> None:
    report = ConnectionReport(checked_at=NOW, credential_expires_at=NOW + timedelta(days=2))

    assert issue(Connection(credentials="token"), report, NOW) is None


# --- Claude Code's credentials ------------------------------------------------------------------


def test_a_stored_login_expires_as_claude_code_says_warned_a_week_before() -> None:
    connection: Connection = (
        FakeClaude(stored=True, token=True).provider().connection(ProviderSettings())
    )

    assert (connection.credentials, connection.expires_at) == ("login", LOGIN_EXPIRES)
    assert connection.warn_before == timedelta(days=7)
    assert connection.account_models


def test_a_token_expires_a_year_after_the_teacher_created_it() -> None:
    options = ClaudeCodeOptions(token_created_on=date(2026, 2, 1))

    connection: Connection = (
        FakeClaude(token=True).provider().connection(ProviderSettings(options=options.json()))
    )

    assert connection.credentials == "token"
    assert connection.expires_at == datetime(2027, 2, 1, tzinfo=UTC)
    assert connection.warn_before == timedelta(days=30)
    assert not connection.account_models
    warned: ProviderIssue | None = issue(connection, None, datetime(2027, 1, 5, tzinfo=UTC))
    assert warned is not None
    assert warned.kind == "expires_soon"


def test_a_token_without_its_date_has_no_known_expiry() -> None:
    connection: Connection = FakeClaude(token=True).provider().connection(ProviderSettings())

    assert connection.expires_at is None


@pytest.mark.parametrize(
    ("claude", "trouble"),
    [
        (FakeClaude(stored=True, version="2.1.300"), "wrong_version"),
        (None, "unavailable"),
    ],
)
def test_claude_codes_trouble(claude: FakeClaude | None, trouble: Trouble) -> None:
    provider: ClaudeCodeProvider = claude.provider() if claude else ClaudeCodeProvider(None)

    assert provider.connection(ProviderSettings()).trouble == trouble
    assert provider.available is (claude is not None)
