"""What the AI returns when it reads blank exam material (pass 1 of the import, spec §4.1), and
the checks on it.

The backend's JSON schema fixes the shape; these checks catch what a schema can't: pages and
pictures that exist, figure areas inside the page, positive points. A result that fails is sent
back once with the problems; if it fails again, the import fails with them.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from trace_app.domain.json import JSONValue
from trace_app.domain.points import fits_step

MAX_EXERCISES: Final[int] = 60
MAX_POINTS: Final[Decimal] = Decimal(1000)
STEPS: Final[tuple[Decimal, ...]] = tuple(
    Decimal(step) for step in ("1", "0.5", "0.25", "0.1", "0.05", "0.01")
)
"""Point steps tried, coarsest first, when printed points don't fit the exam's step."""


class _Output(BaseModel):
    model_config = ConfigDict(extra="ignore")


class ImportBox(_Output):
    left: float
    top: float
    right: float
    bottom: float

    def valid(self) -> bool:
        return 0 <= self.left < self.right <= 1 and 0 <= self.top < self.bottom <= 1


class ImportFigure(_Output):
    """A figure the task needs: an area of a page (`page`, `box`), or a picture embedded in a
    Word file (`picture`); the other is 0."""

    name: str
    description: str = ""
    page: int = 0
    box: ImportBox = ImportBox(left=0, top=0, right=0, bottom=0)
    picture: int = 0


class ImportedExercise(_Output):
    label: str = ""
    """As printed ("2a"); empty if none is printed."""
    title: str = ""
    task: str
    """Markdown, word for word; figures placed as `![…](figure:name)`."""
    max_points: Decimal
    points_printed: bool
    """False: the AI proposed `max_points`, as none were printed."""
    sample_solution: str = ""
    """Printed in the material, word for word; never written by the AI in this pass."""
    rubric_text: str = ""
    """A marking scheme printed in the material, word for word: for pass 2."""
    pages: list[int] = Field(default=[], max_length=50)
    figures: list[ImportFigure] = Field(default=[], max_length=20)


class ImportOutput(_Output):
    exercises: list[ImportedExercise] = Field(max_length=MAX_EXERCISES)
    notes: list[str] = Field(default=[], max_length=20)
    """For the teacher, about the material as a whole."""


@dataclass(frozen=True)
class CheckedImport:
    output: ImportOutput | None
    problems: tuple[str, ...] = ()
    """In English, for the AI (sent back with the retry) and the job's error."""


def check_import(raw: JSONValue, pages: int, pictures: Collection[int]) -> CheckedImport:
    """`raw` (the backend's structured output) against the material: `pages` pages and the
    pictures from Word files with these numbers were sent (a picture TRACE can't read keeps its
    number in the text but isn't sent)."""
    try:
        output: ImportOutput = ImportOutput.model_validate(obj=raw)
    except ValidationError as error:
        where: str = "; ".join(
            f"{'.'.join(str(part) for part in e['loc']) or 'result'}: {e['msg']}"
            for e in error.errors()[:5]
        )
        return CheckedImport(output=None, problems=(f"The result doesn't fit the schema: {where}",))
    problems: list[str] = []
    if not output.exercises:
        problems.append("No exercise was returned")
    for number, exercise in enumerate(output.exercises, start=1):
        problems.extend(_problems(number, exercise, pages, pictures))
    if problems:
        return CheckedImport(output=None, problems=tuple(problems[:10]))
    return CheckedImport(output=output)


def _problems(
    number: int, exercise: ImportedExercise, pages: int, pictures: Collection[int]
) -> list[str]:
    which: str = f"Exercise {number} ({exercise.label or 'no label'})"
    found: list[str] = []
    if not exercise.task.strip():
        found.append(f"{which}: its task is empty")
    if not 0 < exercise.max_points <= MAX_POINTS:
        found.append(f"{which}: max_points must be above 0 and at most {MAX_POINTS}")
    if any(not 1 <= page <= pages for page in exercise.pages):
        found.append(f"{which}: pages must be between 1 and {pages}")
    for figure in exercise.figures:
        if figure.picture:
            if figure.picture not in pictures:
                found.append(f"{which}, figure {figure.name}: there is no picture {figure.picture}")
            elif figure.page:
                found.append(f"{which}, figure {figure.name}: give a page or a picture, not both")
        elif not 1 <= figure.page <= pages:
            found.append(f"{which}, figure {figure.name}: page must be between 1 and {pages}")
        elif not figure.box.valid():
            found.append(
                f"{which}, figure {figure.name}: its box must lie within the page "
                "(0 <= left < right <= 1, 0 <= top < bottom <= 1)"
            )
    return found


def problems_note(problems: Sequence[str]) -> str:
    """The problems as a list for the AI's second attempt."""
    return "\n".join(f"- {problem}" for problem in problems)


def point_step_for(points: Decimal, step: Decimal) -> Decimal:
    """The exam's point step if printed `points` fit it, else the coarsest step they fit
    (4.5 points with step 1: 0.5)."""
    if fits_step(points, step):
        return step
    return next((candidate for candidate in STEPS if fits_step(points, candidate)), STEPS[-1])


def proposed_points(points: Decimal, step: Decimal) -> Decimal:
    """Points the AI proposed, rounded to the exam's point step (at least one step)."""
    return max(step, (points / step).quantize(Decimal(1)) * step)


def next_label(taken: set[str]) -> str:
    """The number after the highest leading number among `taken` ("1", "2a" -> "3")."""
    numbers: list[int] = []
    for label in taken:
        digits: str = ""
        for character in label:
            if not character.isdigit():
                break
            digits += character
        if digits:
            numbers.append(int(digits))
    number: int = max(numbers, default=0) + 1
    while str(number) in taken:
        number += 1
    return str(number)
