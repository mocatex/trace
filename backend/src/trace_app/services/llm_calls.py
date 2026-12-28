"""Storing an AI call other than grading one answer (the exam import, rubric drafts, the cohort
pass): at once, in its own transaction, so a call made is never lost (spec §7)."""

import time
from collections.abc import Sequence

from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.grading import LLMCall
from trace_app.llm.backend import AiRequest, GraderBackend, GradeReply


def store_call(
    sessions: sessionmaker[Session],
    backend: GraderBackend,
    exam_id: int,
    request: AiRequest,
    started: float,
    reply: GradeReply | None = None,
    problems: str | None = None,
    error: str | None = None,
    raw: str | None = None,
    exercise_id: int | None = None,
    rubric_version_id: int | None = None,
    pseudonyms: Sequence[str] = (),
) -> int:
    """The call's id. A failed call keeps what the backend answered (`raw`), if anything;
    `pseudonyms`: every one the request sent."""
    call = LLMCall(
        exam_id=exam_id,
        exercise_id=exercise_id,
        rubric_version_id=rubric_version_id,
        purpose=request.purpose,
        backend=backend.name,
        model=reply.model if reply is not None else None,
        prompt_version=request.prompt_version,
        attempt=request.attempt,
        pseudonyms=list(pseudonyms),
        request=request.record(),
        response_raw=reply.raw if reply is not None else raw,
        usage=reply.usage.record() if reply is not None else None,
        status=_status(reply, problems),
        error=error or problems,
        duration_ms=round((time.monotonic() - started) * 1000),
    )
    with sessions() as session:
        session.add(instance=call)
        session.commit()
        return call.id


def _status(reply: GradeReply | None, problems: str | None) -> str:
    if reply is None:
        return "error"
    return "ok" if problems is None else "invalid"
