"""Asking the AI, the same way for everything TRACE asks (grading an answer, the cohort pass, the
exam import, rubric drafts): the result is checked and, if it can't be used, asked for once more
with its problems. Every call is stored as soon as it returns, in its own transaction, so a call
made is never lost (spec §7)."""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.models.grading import LLMCall
from trace_app.domain.json import JSONValue
from trace_app.jobs.handler import UsageLimitReachedError
from trace_app.llm.backend import (
    AiRequest,
    GraderBackend,
    GradeReply,
    GradeRequest,
    GraderError,
    GraderUnavailableError,
    UsageLimitError,
)


@dataclass(frozen=True)
class CallAbout:
    """What a call is about: stored with it."""

    exam_id: int
    exercise_id: int | None = None
    rubric_version_id: int | None = None
    pseudonyms: tuple[str, ...] = ()
    """Every one the request sends."""


@dataclass(frozen=True)
class Verdict[T, P]:
    """A result after its checks."""

    value: T | None
    """None if it can't be used."""
    problems: Sequence[P] = ()
    """What the second attempt is told. A result with a value and problems is asked for once
    more too, but taken if the second try isn't better."""
    note: str = ""
    """The problems as text, stored with the call."""


@dataclass(frozen=True)
class Asked[T]:
    value: T | None
    """None if neither try gave a usable result (`trouble` says why)."""
    call_id: int
    """The last call."""
    model: str | None
    """Who answered it."""
    trouble: str = ""


def ask_twice[R: (GradeRequest, AiRequest), T, P](
    sessions: sessionmaker[Session],
    backend: GraderBackend,
    about: CallAbout,
    send: Callable[[R], GradeReply],
    build: Callable[[Sequence[P]], R],
    check: Callable[[JSONValue], Verdict[T, P]],
) -> Asked[T]:
    """The checked result; once more if the first try fails (`build` gets its problems, if it
    had a result). UsageLimitReachedError: the job pauses. GraderUnavailableError: it fails."""
    request: R = build(())
    usable: T | None = None
    call_id: int = 0
    model: str | None = None
    trouble: str = ""
    for attempt in (1, 2):
        started: float = time.monotonic()
        try:
            reply: GradeReply = send(request)
        except UsageLimitError as error:
            raise UsageLimitReachedError(resume_after=error.resume_after) from error
        except GraderUnavailableError:
            raise
        except GraderError as error:
            trouble = str(error) or type(error).__name__
            call_id = _store(
                sessions, backend, about, request, started, error=trouble, raw=error.raw
            )
            request = replace(request, attempt=attempt + 1)
            continue
        verdict: Verdict[T, P] = check(reply.output)
        trouble, model = verdict.note, reply.model
        call_id = _store(
            sessions, backend, about, request, started, reply=reply, problems=trouble or None
        )
        if verdict.value is not None:
            usable = verdict.value
            if not verdict.problems:
                break
        request = build(verdict.problems)
    return Asked(value=usable, call_id=call_id, model=model, trouble=trouble)


def _store(
    sessions: sessionmaker[Session],
    backend: GraderBackend,
    about: CallAbout,
    request: GradeRequest | AiRequest,
    started: float,
    reply: GradeReply | None = None,
    problems: str | None = None,
    error: str | None = None,
    raw: str | None = None,
) -> int:
    """The call's id. A failed call keeps what the backend answered (`raw`), if anything."""
    call = LLMCall(
        exam_id=about.exam_id,
        exercise_id=about.exercise_id,
        rubric_version_id=about.rubric_version_id,
        purpose=request.purpose,
        backend=backend.name,
        model=reply.model if reply is not None else None,
        prompt_version=request.prompt_version,
        attempt=request.attempt,
        pseudonyms=list(about.pseudonyms),
        request=request.record(),
        response_raw=reply.raw if reply is not None else raw,
        usage=reply.usage.record() if reply is not None else None,
        status="error" if reply is None else ("invalid" if problems is not None else "ok"),
        error=error or problems,
        duration_ms=round((time.monotonic() - started) * 1000),
    )
    with sessions() as session:
        session.add(instance=call)
        session.commit()
        return call.id
