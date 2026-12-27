"""The fake grader: stands in for the AI at no cost, in development, in tests and to try runs
in the browser (build plan §3.8).

Its results are repeatable: the same answer and attempt always get the same points, flags and
mistakes. It grades every criterion with a random multiple of the point step, flags some
answers, sometimes returns a result whose points don't add up (some answers on both attempts),
and can be slowed down or made to hit a usage limit, so that pausing, schedules and limits can
be tried in real time.
"""

import json
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from random import Random
from typing import Final

from trace_app.domain.exam_settings import Language
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.domain.points import points_text
from trace_app.llm.backend import (
    GraderBackend,
    GradeReply,
    GradeRequest,
    ImageBlock,
    ModelOption,
    TextBlock,
    Usage,
    UsageLimitError,
)
from trace_app.llm.provider import (
    Connection,
    ConnectionReport,
    LoginFlow,
    ModelChoice,
    ModelList,
    ProviderId,
    ProviderSettings,
    SelfTest,
    Task,
)

MODEL: Final[str] = "fake"
_IMAGE_TOKENS: Final[int] = 1500
"""About what a cut-out answer costs a real model."""


@dataclass(frozen=True)
class FakeSettings:
    delay_seconds: float = 0
    """How long each answer takes, to watch a run go."""
    flag_percent: int = 10
    """Share of the answers it flags as ambiguous."""
    invalid_percent: int = 5
    """Share of the attempts whose points don't add up (rejected, then tried once more)."""
    usage_limit_until: datetime | None = None
    """Until then every call hits the usage limit."""

    @classmethod
    def of(cls, options: JSONObject) -> FakeSettings:
        """From its stored options; what's missing is taken from `IN_TRACE`."""
        until: JSONValue = options.get("usage_limit_until")
        return cls(
            delay_seconds=_number(options.get("delay_seconds"), IN_TRACE.delay_seconds),
            flag_percent=int(_number(options.get("flag_percent"), IN_TRACE.flag_percent)),
            invalid_percent=int(_number(options.get("invalid_percent"), IN_TRACE.invalid_percent)),
            usage_limit_until=datetime.fromisoformat(until) if isinstance(until, str) else None,
        )

    def json(self) -> JSONObject:
        return {
            "delay_seconds": self.delay_seconds,
            "flag_percent": self.flag_percent,
            "invalid_percent": self.invalid_percent,
            "usage_limit_until": self.usage_limit_until.isoformat()
            if self.usage_limit_until is not None
            else None,
        }


IN_TRACE: Final[FakeSettings] = FakeSettings(delay_seconds=1.0)
"""In TRACE (not in tests): 1 s per answer, so a run can be watched; 10 % flags, 5 % broken
results."""


def _number(value: JSONValue, default: float) -> float:
    return (
        float(value) if isinstance(value, int | float) and not isinstance(value, bool) else default
    )


_TEXTS: Final[dict[Language, dict[str, str]]] = {
    "de": {
        "transcription": "(Testgrader) Antwort von {pseudonym}",
        "comment": "Testbewertung: {points} von {max} Punkten.",
        "feedback": "Testbewertung, nicht von einer KI: der Ansatz ist nachvollziehbar. "
        "Prüfen Sie die Schritte, bei denen Punkte fehlen.",
        "flag": "Testgrader: diese Antwort ist zum Ausprobieren markiert.",
    },
    "en": {
        "transcription": "(Test grader) Answer of {pseudonym}",
        "comment": "Test grade: {points} of {max} points.",
        "feedback": "Test grade, not by an AI: the approach is clear. Check the steps where "
        "points are missing.",
        "flag": "Test grader: this answer is flagged to try things out.",
    },
}


class FakeBackend:
    name: str = "fake"

    def __init__(self, settings: Callable[[], FakeSettings] = FakeSettings) -> None:
        self._settings: Callable[[], FakeSettings] = settings
        """Read at every call, so a change in Settings counts from the next answer on."""

    def grade(self, request: GradeRequest) -> GradeReply:
        settings: FakeSettings = self._settings()
        now: datetime = datetime.now(tz=UTC)
        if settings.usage_limit_until is not None and now < settings.usage_limit_until:
            raise UsageLimitError(resume_after=settings.usage_limit_until)
        if settings.delay_seconds > 0:
            time.sleep(settings.delay_seconds)
        output: JSONObject = _grade(request, settings)
        raw: str = json.dumps(output, ensure_ascii=False)
        return GradeReply(output=output, raw=raw, model=MODEL, usage=_usage(request, raw))


class FakeProvider:
    """The fake grader as a provider: one model, nothing to log in to; its options are how it
    behaves (Settings, only while TRACE runs with it)."""

    id: ProviderId = "fake"
    available: bool = True
    login: LoginFlow | None = None

    def connection(self, settings: ProviderSettings) -> Connection:
        return Connection(credentials="not_needed", account_models=True)

    def models(self) -> ModelList:
        return ModelList(models=[ModelOption(id=MODEL, label="Fake grader")], source="account")

    def default_choice(self, listing: ModelList, task: Task) -> ModelChoice:
        return ModelChoice(model=MODEL)

    def newer(self, listing: ModelList, choice: ModelChoice) -> ModelOption | None:
        return None  # only ever one model

    def check(self, settings: ProviderSettings, now: datetime) -> ConnectionReport:
        return ConnectionReport(checked_at=now)

    def grader(
        self,
        settings: Callable[[], ProviderSettings],
        report: Callable[[ConnectionReport], None],
    ) -> GraderBackend:
        return FakeBackend(lambda: FakeSettings.of(settings().options))

    def self_test(self, settings: ProviderSettings, with_grading: bool) -> SelfTest | None:
        return None  # nothing outside TRACE to check


def _grade(request: GradeRequest, settings: FakeSettings) -> JSONObject:
    rng = Random(f"{request.pseudonym}|{request.attempt}")
    texts: dict[str, str] = _TEXTS[request.language]
    step: Decimal = request.point_step
    breakdown: list[JSONValue] = []
    total: Decimal = Decimal(0)
    for criterion in request.rubric.criteria:
        steps: int = int(criterion.max_points / step)
        # Mostly good answers, as in a real class: more points are likelier.
        share: float = math.sqrt(rng.random())
        points: Decimal = step * min(steps, round(steps * share))
        total += points
        comment: str = texts["comment"].format(
            points=points_text(points), max=points_text(criterion.max_points)
        )
        breakdown.append(
            {"criterion_id": criterion.id, "points": float(points), "comment": comment}
        )
    flagged: bool = rng.random() * 100 < settings.flag_percent
    broken: bool = rng.random() * 100 < settings.invalid_percent
    return {
        "pseudonym": request.pseudonym,
        "transcription": texts["transcription"].format(pseudonym=request.pseudonym),
        "breakdown": breakdown,
        # A broken result: its points don't add up.
        "points": float(total + step if broken else total),
        "feedback": texts["feedback"],
        "flags": [{"type": "ambiguous", "reason": texts["flag"], "region_hint": ""}]
        if flagged
        else [],
    }


def _usage(request: GradeRequest, raw: str) -> Usage:
    """Roughly what a real model would report."""
    blocks = (*request.exercise, *request.answer)
    text: int = len(request.system) + sum(len(b.text) for b in blocks if isinstance(b, TextBlock))
    images: int = sum(isinstance(b, ImageBlock) for b in blocks)
    return Usage(input_tokens=text // 4 + images * _IMAGE_TOKENS, output_tokens=len(raw) // 4)
