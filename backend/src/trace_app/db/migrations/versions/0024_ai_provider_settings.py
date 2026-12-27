"""The AI provider's settings under one key per provider (M8 step 2b).

Claude Code's and the fake grader's settings were stored as providers of their own kind; now
every provider has the same shape (`ProviderSettings`: a model per task, where they were picked
from, and its own options), stored as "ai.<provider>", with its last call's report as
"ai.<provider>.report". Only rows move; no table changes.

Revision 0024, after 0023, created 2026-12-27 18:00.
"""

import json
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    claude: dict[str, Any] | None = _value("claude_code")
    if claude is not None:
        _move(
            "claude_code",
            "ai.claude_code",
            {
                "grading": claude.get("grading"),
                "preparing": claude.get("preparing"),
                "listed_from": claude.get("listed_from", "account"),
                "options": {
                    "allow_extra_usage": claude.get("allow_extra_usage") is True,
                    "token_created_on": None,
                },
            },
        )
    report: dict[str, Any] | None = _value("claude_code_report")
    if report is not None:
        _move("claude_code_report", "ai.claude_code.report", report)
    fake: dict[str, Any] | None = _value("fake_grader")
    if fake is not None:
        _move(
            "fake_grader",
            "ai.fake",
            {"grading": None, "preparing": None, "listed_from": None, "options": fake},
        )


def downgrade() -> None:
    claude: dict[str, Any] | None = _value("ai.claude_code")
    if claude is not None:
        options: dict[str, Any] = claude.get("options") or {}
        _move(
            "ai.claude_code",
            "claude_code",
            {
                "grading": claude.get("grading"),
                "preparing": claude.get("preparing"),
                "allow_extra_usage": options.get("allow_extra_usage") is True,
                "listed_from": claude.get("listed_from") or "account",
            },
        )
    report: dict[str, Any] | None = _value("ai.claude_code.report")
    if report is not None:
        _move("ai.claude_code.report", "claude_code_report", report)
    fake: dict[str, Any] | None = _value("ai.fake")
    if fake is not None:
        _move("ai.fake", "fake_grader", fake.get("options") or {})


def _value(key: str) -> dict[str, Any] | None:
    found: Any = (
        op.get_bind()
        .execute(sa.text("SELECT value FROM setting WHERE key = :key"), {"key": key})
        .scalar()
    )
    if found is None:
        return None
    value: Any = json.loads(found) if isinstance(found, str) else found
    return value if isinstance(value, dict) else None


def _move(old: str, new: str, value: dict[str, Any]) -> None:
    op.get_bind().execute(
        sa.text("UPDATE setting SET key = :new, value = :value WHERE key = :old"),
        {"old": old, "new": new, "value": json.dumps(value)},
    )
