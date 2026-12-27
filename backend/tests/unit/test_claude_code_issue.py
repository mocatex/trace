"""Which warning about Claude Code the sidebar and Settings show (spec §7.5)."""

from datetime import UTC, datetime, timedelta

import pytest

from trace_app.llm.claude_cli import ClaudeCliStatus
from trace_app.llm.claude_code import CliReport
from trace_app.services.claude_code import ClaudeCodeIssue, issue

NOW: datetime = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


def status(
    version: str | None = "2.1.346",
    *,
    logged_in: bool = True,
    login_expires_at: datetime | None = None,
) -> ClaudeCliStatus:
    return ClaudeCliStatus(
        version=version,
        expected_version="2.1.346",
        logged_in=logged_in,
        auth_method=None,
        login_expires_at=login_expires_at,
    )


def expiring_in(days: float) -> CliReport:
    return CliReport(checked_at=NOW, credential_expires_at=NOW + timedelta(days=days))


def test_nothing_to_fix() -> None:
    assert issue(status(), expiring_in(31), NOW) is None
    assert issue(status(), None, NOW) is None  # no call yet: nothing known to warn about


@pytest.mark.parametrize(
    ("found", "kind"),
    [
        (status(None), "missing"),
        (status("2.1.300"), "wrong_version"),
        (status(logged_in=False), "not_logged_in"),
    ],
)
def test_what_claude_code_says_comes_first(found: ClaudeCliStatus, kind: str) -> None:
    failed = CliReport(checked_at=NOW, problem="Not logged in · Please run /login")

    found_issue: ClaudeCodeIssue | None = issue(found, failed, NOW)

    assert found_issue is not None
    assert (found_issue.kind, found_issue.severity) == (kind, "error")


def test_a_failed_call() -> None:
    failed = CliReport(
        checked_at=NOW,
        problem="Failed to authenticate. API Error: 401 OAuth access token is invalid.",
    )

    assert issue(status(), failed, NOW) == ClaudeCodeIssue(
        kind="failed", severity="error", message=failed.problem
    )


def test_the_login_expires_within_30_days() -> None:
    report: CliReport = expiring_in(30)

    assert issue(status(), report, NOW) == ClaudeCodeIssue(
        kind="expires_soon", severity="warning", expires_at=report.credential_expires_at
    )


def test_the_login_has_expired() -> None:
    report: CliReport = expiring_in(-1)

    assert issue(status(), report, NOW) == ClaudeCodeIssue(
        kind="expired", severity="error", expires_at=report.credential_expires_at
    )


def test_before_any_call_a_stored_logins_expiry_counts() -> None:
    expires: datetime = NOW + timedelta(days=3)

    found: ClaudeCodeIssue | None = issue(status(login_expires_at=expires), None, NOW)

    assert found == ClaudeCodeIssue(kind="expires_soon", severity="warning", expires_at=expires)
