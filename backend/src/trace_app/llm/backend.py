"""The grader as the rest of TRACE sees it (spec §7.5, build plan §3.8): a request goes in, the
AI's structured output comes back. Which backend answers (the fake grader, Claude Code, the
API) is a setting; nothing outside `llm/` knows the difference.

A request holds only what the AI may see: the exercise (task, sample solution, rubric, figures)
and the answer, named by its pseudonym. No names, file names or database ids ever go in one.
"""

import base64
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from trace_app.domain.exam_settings import Language
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.domain.rubric import Rubric


@dataclass(frozen=True)
class TextBlock:
    text: str


@dataclass(frozen=True)
class ImageBlock:
    media_type: str
    """image/png, image/jpeg or image/webp: what the AI reads."""
    data: bytes

    def base64(self) -> str:
        return base64.b64encode(self.data).decode("ascii")


type Block = TextBlock | ImageBlock


@dataclass(frozen=True)
class GradeRequest:
    """Pass 1 for one answer. The exercise's blocks are the same for every answer of the
    exercise and come first, so a backend that caches can reuse them; the answer follows."""

    prompt_version: str
    system: str
    exercise: tuple[Block, ...]
    answer: tuple[Block, ...]
    """The answer's pictures (or text), named by `pseudonym`; on a second attempt also what was
    wrong with the first."""
    schema: JSONObject
    """The JSON schema the result must follow."""
    pseudonym: str
    attempt: int = 1
    """2: the first result failed the checks and is asked for again."""
    # Not sent: what the result is checked against (and what the fake grader grades with).
    rubric: Rubric = field(default_factory=Rubric)
    point_step: Decimal = Decimal("0.5")
    language: Language = "de"

    @property
    def purpose(self) -> str:
        """As stored with the call, like `AiRequest.purpose`."""
        return "grade"

    def record(self) -> JSONObject:
        """The request as it's stored with the call, for reproducibility: every text in full,
        each picture by its checksum and size (the pictures can be cut again from the
        scans)."""
        return {
            "prompt_version": self.prompt_version,
            "attempt": self.attempt,
            "system": self.system,
            "exercise": [_record(block) for block in self.exercise],
            "answer": [_record(block) for block in self.answer],
            "schema": self.schema,
        }


@dataclass(frozen=True)
class AiRequest:
    """A request other than grading an answer, e.g. reading a blank exam into exercises (spec
    §4.1): its blocks in order, and the JSON schema the result must follow."""

    purpose: str
    """As stored with the call (`LLMCall.purpose`), e.g. "exam_import"."""
    prompt_version: str
    system: str
    blocks: tuple[Block, ...]
    schema: JSONObject
    attempt: int = 1
    """2: the first result failed the checks and is asked for again."""
    timeout_seconds: float = 600
    """Reading a whole exam takes longer than grading one answer."""
    # Not sent: what the fake grader reads instead of the pictures (e.g. each page's text).
    material: JSONObject = field(default_factory=dict)

    def record(self) -> JSONObject:
        """As stored with the call: every text in full, each picture by its checksum and size
        (the pictures can be rendered again from the stored files)."""
        return {
            "prompt_version": self.prompt_version,
            "attempt": self.attempt,
            "system": self.system,
            "blocks": [_record(block) for block in self.blocks],
            "schema": self.schema,
        }


def _record(block: Block) -> JSONObject:
    match block:
        case TextBlock(text=text):
            return {"type": "text", "text": text}
        case ImageBlock(media_type=media_type, data=data):
            return {
                "type": "image",
                "media_type": media_type,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
            }


@dataclass(frozen=True)
class Usage:
    """What a call used, as the backend reports it (0 where it doesn't)."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None
    """Only with the API; a subscription has no price per call."""

    def record(self) -> JSONObject:
        """As stored with the call."""
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "cost_usd": self.cost_usd,
        }


@dataclass(frozen=True)
class GradeReply:
    """What came back for a grade or another request (`AiRequest`)."""

    output: JSONValue
    """The structured result, not checked yet (e.g. `domain.grading.check_grade`)."""
    raw: str
    """The backend's whole response, stored with the call."""
    model: str
    usage: Usage = field(default_factory=Usage)


class GraderError(Exception):
    """The call failed (timeout, refusal, broken response): the answer is tried again later or
    graded by hand."""

    def __init__(self, message: str = "", raw: str | None = None) -> None:
        super().__init__(message)
        self.raw: str | None = raw
        """What the backend answered, if anything: stored with the call."""


class GraderUnavailableError(GraderError):
    """The grader can't work at all (not installed, not logged in): no answer can be graded,
    so the run stops with this message instead of flagging every answer."""


class UsageLimitError(GraderError):
    """The subscription's usage limit is reached: the run pauses until `resume_after`."""

    def __init__(self, resume_after: datetime) -> None:
        super().__init__(f"Usage limit reached until {resume_after.isoformat()}")
        self.resume_after: datetime = resume_after


@dataclass(frozen=True)
class ModelOption:
    """A model as its backend lists it. Names change with every release, so TRACE never
    hard-codes them: it asks the backend (spec §7.5)."""

    id: str
    """The exact model, e.g. "claude-opus-5-6": what a setting stores."""
    label: str
    """e.g. "Opus 5.6"."""
    description: str = ""
    efforts: tuple[str, ...] = ()
    """The effort levels it accepts ("low" … "max"); empty if it has none."""
    older: bool = False
    """The backend lists it among its older models."""


class GraderBackend(Protocol):
    name: str
    """"fake", "cli" or "api": stored with every call."""

    def grade(self, request: GradeRequest) -> GradeReply:
        """The AI's result for one answer. GraderError if the call fails."""
        ...

    def ask(self, request: AiRequest) -> GradeReply:
        """The AI's result for another request (e.g. an exam import). GraderError if the call
        fails."""
        ...
