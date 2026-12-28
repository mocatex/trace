"""Calibration examples (spec §4.5): which answers TRACE suggests, and the checks of the
teacher's points.

TRACE suggests answers that differ: a short, a medium and a long one, by how much is written
(the ink measured for blank answers). Blank answers are never suggested.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from trace_app.domain.points import fits_step, points_text
from trace_app.domain.rubric import Rubric

SUGGESTED: Final[int] = 3
"""Examples TRACE suggests per exercise."""
MIN_EXAMPLES: Final[int] = 2
"""Examples an exercise keeps at least: removing stops here."""
MIN_ANSWERS: Final[int] = 5
"""Written answers an exercise needs for examples: with fewer, it gets none (examples leave
too few answers for the AI)."""


@dataclass(frozen=True)
class Candidate:
    """An answer that may become an example: written, with how much ink it has."""

    sheet_id: int
    ink: float


def _ranked(candidates: Sequence[Candidate]) -> list[int]:
    return [c.sheet_id for c in sorted(candidates, key=lambda c: (c.ink, c.sheet_id))]


def suggest(candidates: Sequence[Candidate], count: int = SUGGESTED) -> list[int]:
    """`count` answers spread over how much is written (shortest first): one from each part
    when the answers are split into `count` parts by length, from its middle."""
    ranked: list[int] = _ranked(candidates)
    if len(ranked) < count:
        return ranked
    size: float = len(ranked) / count
    return [ranked[int(size * part + size / 2)] for part in range(count)]


def replacement(
    candidates: Sequence[Candidate], taken: Sequence[int], replaced: int, count: int = SUGGESTED
) -> int | None:
    """Another answer instead of `replaced`: the next one by length in the same part (short,
    medium, long), wrapping around; if that part has no other, the nearest free one by length.
    None if every answer is taken."""
    ranked: list[int] = _ranked(candidates)
    if replaced not in ranked:
        free: list[int] = [s for s in ranked if s not in taken]
        return free[0] if free else None
    position: int = ranked.index(replaced)
    size: float = len(ranked) / count
    part: int = min(int(position / size), count - 1)
    start, end = round(size * part), round(size * (part + 1))
    in_part: list[int] = ranked[start:end]
    index: int = in_part.index(replaced)
    for step in range(1, len(in_part)):
        sheet: int = in_part[(index + step) % len(in_part)]
        if sheet not in taken:
            return sheet
    others: list[int] = sorted(
        (s for s in ranked if s not in taken and s != replaced),
        key=lambda s: abs(ranked.index(s) - position),
    )
    return others[0] if others else None


def points_problems(rubric: Rubric, point_step: Decimal, points: dict[str, Decimal]) -> list[str]:
    """What's wrong with the teacher's points per criterion (by criterion id); [] if they fit
    the rubric: every criterion once, from 0 to its maximum, in the point step."""
    problems: list[str] = []
    known: set[str] = {c.id for c in rubric.criteria}
    problems += [f"There is no criterion {c!r}" for c in points if c not in known]
    for criterion in rubric.criteria:
        given: Decimal | None = points.get(criterion.id)
        if given is None:
            problems.append(f"Criterion {criterion.id!r} has no points")
        elif not Decimal(0) <= given <= criterion.max_points:
            problems.append(
                f"Criterion {criterion.id!r}: {points_text(given)} isn't between 0 and "
                f"{points_text(criterion.max_points)}"
            )
        elif not fits_step(given, point_step):
            problems.append(
                f"Criterion {criterion.id!r}: {points_text(given)} isn't a multiple of "
                f"{points_text(point_step)}"
            )
    return problems
