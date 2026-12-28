"""The cohort pass's result (spec §4.5, pass 2), and the checks it must pass.

The AI returns observations for the teacher (a common mistake, a question that can be read two
ways, a gap in the rubric) and consistency warnings (answers that look alike but got different
points). It may only name pseudonyms it was sent; a warning compares at least two answers. A
result that fails a check is asked for once more, with its problems.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

MIN_ANSWERS: Final[int] = 5
"""An exercise with fewer answers graded by the AI gets no cohort pass: too few to compare."""

type ObservationType = Literal["common_mistake", "ambiguous_question", "rubric_gap"]
OBSERVATION_TYPES: Final[tuple[ObservationType, ...]] = (
    "common_mistake",
    "ambiguous_question",
    "rubric_gap",
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ObservationOutput(_Strict):
    type: ObservationType
    description: str
    pseudonyms: list[str]


class WarningOutput(_Strict):
    description: str
    pseudonyms: list[str]


class CohortOutput(_Strict):
    observations: list[ObservationOutput]
    consistency_warnings: list[WarningOutput]


@dataclass(frozen=True)
class Finding:
    """One observation or warning as it's stored: its pseudonyms each once, in the order the
    AI named them."""

    type: str
    """An observation's type, or "consistency" for a warning."""
    description: str
    pseudonyms: tuple[str, ...]


@dataclass(frozen=True)
class CheckedCohort:
    findings: list[Finding] | None
    """None: the result failed a check (`problems` says why)."""
    problems: list[str]
    """In English, for the AI's second try and the logs."""


def check_cohort(output: object, sent: Collection[str]) -> CheckedCohort:
    try:
        parsed: CohortOutput = CohortOutput.model_validate(obj=output)
    except ValidationError as error:
        return CheckedCohort(
            findings=None,
            problems=[f"The result doesn't fit the schema: {error.error_count()} errors"],
        )
    problems: list[str] = []
    findings: list[Finding] = []
    known: set[str] = set(sent)
    items: list[tuple[str, str, list[str]]] = [
        (o.type, o.description, o.pseudonyms) for o in parsed.observations
    ] + [("consistency", w.description, w.pseudonyms) for w in parsed.consistency_warnings]
    for number, (kind, description, pseudonyms) in enumerate(items, start=1):
        named: tuple[str, ...] = _once(p.strip() for p in pseudonyms)
        unknown: list[str] = [p for p in named if p not in known]
        what: str = "Warning" if kind == "consistency" else "Observation"
        if unknown:
            problems.append(f"{what} {number} names pseudonyms that weren't sent: {unknown}")
        if not description.strip():
            problems.append(f"{what} {number} has no description")
        if kind == "consistency" and len(named) < 2:
            problems.append(f"Warning {number} must name at least two answers")
        findings.append(Finding(type=kind, description=description.strip(), pseudonyms=named))
    return CheckedCohort(findings=None if problems else findings, problems=problems)


def _once(values: Iterable[str]) -> tuple[str, ...]:
    """Each once, in their first order; empty ones left out."""
    return tuple(dict.fromkeys(value for value in values if value))
