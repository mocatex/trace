"""The fake grader: stands in for the AI at no cost, in development, in tests and to try runs
in the browser (build plan §3.8).

Its results are repeatable: the same answer and attempt always get the same points, flags and
mistakes. It grades every criterion with a random multiple of the point step, flags some
answers, sometimes returns a result whose points don't add up (some answers on both attempts),
and can be slowed down or made to hit a usage limit, so that pausing, schedules and limits can
be tried in real time.

For the exam import it reads the PDF's own text instead of the pages: every heading like
"Aufgabe 2 · Methoden (5 Punkte)" or "Exercise 2: Methods (5 points)" starts an exercise, and
the text up to the next heading is its task. Material without such headings becomes one
exercise with proposed points. Its rubric drafts (pass 2) have one criterion with all points, a
sample solution where none is given, and a note on a given marking scheme, with that scheme as
the fix. Its cohort pass names the answers with the fewest points, and warns when the highest
and the lowest are far apart.
"""

import json
import math
import re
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
    AiRequest,
    Block,
    GraderBackend,
    GradeReply,
    GradeRequest,
    GraderError,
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
        blocks: tuple[Block, ...] = (*request.exercise, *request.answer)
        return GradeReply(
            output=output, raw=raw, model=MODEL, usage=_usage(request.system, blocks, raw)
        )

    def ask(self, request: AiRequest) -> GradeReply:
        settings: FakeSettings = self._settings()
        now: datetime = datetime.now(tz=UTC)
        if settings.usage_limit_until is not None and now < settings.usage_limit_until:
            raise UsageLimitError(resume_after=settings.usage_limit_until)
        if request.purpose not in _PREPARING:
            raise GraderError(f"The fake grader can't do {request.purpose}")
        if settings.delay_seconds > 0:
            time.sleep(settings.delay_seconds)
        output: JSONObject = _PREPARING[request.purpose](request.material)
        raw: str = json.dumps(output, ensure_ascii=False)
        return GradeReply(
            output=output, raw=raw, model=MODEL, usage=_usage(request.system, request.blocks, raw)
        )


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
        task: Task = "grading",
    ) -> GraderBackend:
        return FakeBackend(lambda: FakeSettings.of(settings().options))

    def self_test(self, settings: ProviderSettings, with_grading: bool) -> SelfTest | None:
        return None  # nothing outside TRACE to check


def _grade(request: GradeRequest, settings: FakeSettings) -> JSONObject:
    # A clarified rubric gives other points, so grading an exercise again shows a difference.
    clarified: str = f"|{c}" if (c := request.rubric.clarification) else ""
    rng = Random(f"{request.pseudonym}|{request.attempt}{clarified}")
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


def _usage(system: str, blocks: tuple[Block, ...], raw: str) -> Usage:
    """Roughly what a real model would report."""
    text: int = len(system) + sum(len(b.text) for b in blocks if isinstance(b, TextBlock))
    images: int = sum(isinstance(b, ImageBlock) for b in blocks)
    return Usage(input_tokens=text // 4 + images * _IMAGE_TOKENS, output_tokens=len(raw) // 4)


_HEADING: Final[re.Pattern[str]] = re.compile(
    r"^(?:Aufgabe|Exercise|Task)\s+(?P<label>[0-9]+[a-z]?)\s*[·:.\-\u2013]?\s*(?P<title>.*?)\s*"
    r"\((?P<points>[0-9]+(?:[.,][0-9]+)?)\s*(?:Punkte?|points?|P\.?)\)\s*$",
    flags=re.IGNORECASE | re.MULTILINE,
)


def _import(material: JSONObject) -> JSONObject:
    """The exercises found in the pages' own text (see the module's description)."""
    pages: list[str] = [page for page in _texts(material.get("pages")) if page]
    exercises: list[JSONValue] = []
    for number, text in enumerate(pages, start=1):
        headings: list[re.Match[str]] = list(_HEADING.finditer(text))
        for index, heading in enumerate(headings):
            end: int = headings[index + 1].start() if index + 1 < len(headings) else len(text)
            exercises.append(
                {
                    "label": heading["label"],
                    "title": heading["title"],
                    "task": text[heading.end() : end].strip() or "(empty)",
                    "max_points": float(heading["points"].replace(",", ".")),
                    "points_printed": True,
                    "sample_solution": "",
                    "rubric_text": "",
                    "pages": [number],
                    "figures": [],
                }
            )
    if not exercises:
        task: str = "\n\n".join(pages + _texts(material.get("sources"))).strip()
        exercises.append(
            {
                "label": "",
                "title": "",
                "task": task[:2000] or "(empty)",
                "max_points": 4,
                "points_printed": False,
                "sample_solution": "",
                "rubric_text": "",
                "pages": list(range(1, len(pages) + 1)),
                "figures": [],
            }
        )
    return {"exercises": exercises, "notes": []}


def _texts(value: JSONValue) -> list[str]:
    return [item for item in value if isinstance(item, str)] if isinstance(value, list) else []


def _draft(material: JSONObject) -> JSONObject:
    """Pass 2 of the import for one exercise: all points in one criterion."""
    rubric: JSONObject = {
        "criteria": [
            {
                "id": "task",
                "description": "Solved the task",
                "max_points": float(str(material.get("max_points") or 1)),
                "levels": [],
            }
        ],
        "accepted_alternatives": [],
        "common_mistakes": [],
        "notes": "",
    }
    scheme: bool = bool(material.get("marking_scheme"))
    return {
        "sample_solution": ""
        if material.get("solution_given") is True
        else "(Fake sample solution)",
        "solution_findings": "",
        "corrected_solution": "",
        "rubric": rubric,
        "rubric_findings": "(Fake: the marking scheme looks incomplete)" if scheme else "",
        "corrected_rubric": rubric if scheme else {**rubric, "criteria": []},
        "task_findings": "",
        "corrected_task": "",
    }


_COHORT_TEXTS: Final[dict[str, dict[str, str]]] = {
    "de": {
        "mistake": "Testgrader: diese Antworten haben die wenigsten Punkte (zum Ausprobieren).",
        "warning": "Testgrader: höchste und tiefste Punktzahl, zum Ausprobieren verglichen.",
        "group": "Testgrader: drei Antworten als Gruppe, zum Ausprobieren verglichen.",
    },
    "en": {
        "mistake": "Test grader: these answers have the fewest points (to try things out).",
        "warning": "Test grader: the highest and the lowest points, compared to try it out.",
        "group": "Test grader: three answers as a group, compared to try it out.",
    },
}


def _cohort(material: JSONObject) -> JSONObject:
    """The cohort pass: an observation naming the two answers with the fewest points, and a
    consistency warning on the highest and the lowest when they're at least two point steps
    apart. With at least 8 answers, a second warning on a group of three in between.
    Repeatable: the same grades give the same findings."""
    answers: list[tuple[float, str]] = sorted(
        (float(str(a.get("points"))), str(a.get("pseudonym")))
        for a in _objects(material.get("answers"))
    )
    texts: dict[str, str] = _COHORT_TEXTS.get(str(material.get("language")), _COHORT_TEXTS["de"])
    step: float = float(str(material.get("point_step") or 0.5))
    observations: list[JSONValue] = []
    warnings: list[JSONValue] = []
    if len(answers) >= 2:
        observations.append(
            {
                "type": "common_mistake",
                "description": texts["mistake"],
                "pseudonyms": [answers[0][1], answers[1][1]],
            }
        )
        if answers[-1][0] - answers[0][0] >= 2 * step:
            warnings.append(
                {"description": texts["warning"], "pseudonyms": [answers[-1][1], answers[0][1]]}
            )
        group: list[tuple[float, str]] = [answers[-2], answers[len(answers) // 2], answers[1]]
        if len(answers) >= 8 and group[0][0] - group[-1][0] >= 2 * step:
            warnings.append({"description": texts["group"], "pseudonyms": [p for _, p in group]})
    return {"observations": observations, "consistency_warnings": warnings}


def _objects(value: JSONValue) -> list[JSONObject]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


_PREPARING: Final[dict[str, Callable[[JSONObject], JSONObject]]] = {
    "exam_import": _import,
    "exam_import_draft": _draft,
    "cohort": _cohort,
}
"""What the fake grader can do besides grading, by the request's purpose."""
