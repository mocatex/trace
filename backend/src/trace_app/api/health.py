"""GET /api/health: is the backend running, and how is it configured?"""

from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from trace_app import __version__
from trace_app.api.deps import ClaudeCliDep, SessionDep, SettingsDep
from trace_app.config import GraderBackendName
from trace_app.llm.claude_cli import ClaudeCliStatus
from trace_app.services import claude_code
from trace_app.services.claude_code import ClaudeCodeIssue

router = APIRouter(tags=["health"])


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    grader_backend: GraderBackendName
    claude_cli: ClaudeCliStatus | None
    """None when TRACE runs natively (the CLI exists only in the Docker image)."""
    claude_issue: ClaudeCodeIssue | None
    """What to fix about Claude Code, for the sidebar; details in Settings."""
    dev_tools: bool
    """Developer helpers are on (`/api/dev/...`), e.g. the demo job on the Settings page."""


@router.get(path="/health")
def get_health(settings: SettingsDep, claude_cli: ClaudeCliDep, session: SessionDep) -> Health:
    return Health(
        status="ok",
        version=__version__,
        grader_backend=settings.grader_backend,
        claude_cli=claude_cli.status() if claude_cli else None,
        claude_issue=claude_code.issue(
            claude_cli.status(), claude_code.get_report(session), now=datetime.now(tz=UTC)
        )
        if claude_cli
        else None,
        dev_tools=settings.dev_tools_on,
    )
