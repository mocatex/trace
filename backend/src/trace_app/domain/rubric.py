"""The rubric (evaluation matrix) of an exercise, spec §7.2, and its rules.

A draft may be unfinished: `problems()` lists what is still wrong, and the editor shows it.
Only a rubric without problems can be confirmed.

Levels are guidance: the AI may give any multiple of the point step between 0 and a
criterion's maximum, and explains its choice in the feedback.
"""

from collections import Counter
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from trace_app.domain.exam_settings import Language
from trace_app.domain.json import JSONObject
from trace_app.domain.points import Points, fits_step

CriterionId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,30}$")]
"""Short and stable, e.g. "setup"; the AI's breakdown refers to criteria by it."""

Text = Annotated[str, StringConstraints(max_length=5000)]

FOLLOW_ON_DEFAULT: dict[Language, str] = {
    "de": (
        "Folgefehler: Spätere Schritte, die ausgehend von einem früheren Fehler richtig sind, "
        "geben volle Punkte; der Fehler wird nur einmal abgezogen."
    ),
    "en": (
        "Follow-on errors: later steps that are correct given an earlier mistake get full "
        "points; the mistake is deducted only once."
    ),
}
"""What a new rubric says about follow-on errors, in the exam's language (editable)."""


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Level(_Shape):
    points: Points
    when: Text = ""
    """What earns these points, e.g. "Idea right, one sign wrong"."""


class Criterion(_Shape):
    id: CriterionId
    description: Text = ""
    max_points: Points
    levels: list[Level] = Field(default=[], max_length=20)


class Mistake(_Shape):
    description: Text = ""
    criterion: CriterionId
    """The criterion it is deducted from."""
    deduction: Points


class Rubric(_Shape):
    criteria: list[Criterion] = Field(default=[], max_length=50)
    accepted_alternatives: list[Text] = Field(default=[], max_length=50)
    """Other solution paths that are equally valid."""
    common_mistakes: list[Mistake] = Field(default=[], max_length=50)
    follow_on_errors: Text = ""
    notes: Text = ""
    clarification: Text = ""
    """What the teacher added in the review, after seeing the answers, e.g. "Any kind of loop
    counts": it goes before the rest of the rubric (services/exercise_regrades.py)."""


def differ_only_in_clarification(one: JSONObject, other: JSONObject) -> bool:
    """Of two stored rubrics: the same criteria, so points given on one fit the other."""
    left, right = ({k: v for k, v in r.items() if k != "clarification"} for r in (one, other))
    return left == right


def new_rubric(language: Language) -> Rubric:
    """What a new exercise's first draft contains."""
    return Rubric(follow_on_errors=FOLLOW_ON_DEFAULT[language])


ProblemCode = Literal[
    "no_criteria",
    "duplicate_criterion",
    "criterion_without_description",
    "criterion_without_points",
    "criterion_off_step",
    "points_dont_add_up",
    "level_above_maximum",
    "level_off_step",
    "level_without_description",
    "mistake_unknown_criterion",
    "mistake_without_description",
    "mistake_without_deduction",
    "mistake_above_maximum",
    "mistake_off_step",
]


class Problem(BaseModel):
    """Something that keeps a rubric from being confirmed. `code` is translated by the UI;
    `criterion` and `points` fill in its details, the indexes (counted from 0) say which
    field the editor marks."""

    code: ProblemCode
    criterion: str | None = None
    points: Points | None = None
    """For points_dont_add_up: the sum of the criteria (the maximum is the exercise's)."""
    criterion_index: int | None = None
    level_index: int | None = None
    """Within the criterion."""
    mistake_index: int | None = None


def problems(rubric: Rubric, max_points: Decimal, point_step: Decimal) -> list[Problem]:
    """Everything that is still wrong, in the order of the rubric; empty if it can be
    confirmed. `max_points` and `point_step` are the exercise's."""
    found: list[Problem] = []
    if not rubric.criteria:
        found.append(Problem(code="no_criteria"))
    counts: Counter[str] = Counter(c.id for c in rubric.criteria)
    for index, criterion in enumerate(rubric.criteria):
        found += _criterion_problems(
            criterion, index, point_step, duplicate=counts[criterion.id] > 1
        )
    total: Decimal = sum((c.max_points for c in rubric.criteria), start=Decimal(0))
    if rubric.criteria and total != max_points:
        found.append(Problem(code="points_dont_add_up", points=total))
    maxima: dict[str, Decimal] = {c.id: c.max_points for c in rubric.criteria}
    for index, mistake in enumerate(rubric.common_mistakes):
        found += _mistake_problems(
            mistake, index, point_step, maximum=maxima.get(mistake.criterion)
        )
    return found


def _criterion_problems(
    criterion: Criterion, index: int, step: Decimal, duplicate: bool
) -> list[Problem]:
    found: list[Problem] = []

    def add(code: ProblemCode, points: Decimal | None = None, level: int | None = None) -> None:
        found.append(
            Problem(
                code=code,
                criterion=criterion.id,
                points=points,
                criterion_index=index,
                level_index=level,
            )
        )

    if duplicate:
        add(code="duplicate_criterion")
    if not criterion.description.strip():
        add(code="criterion_without_description")
    if criterion.max_points == 0:
        add(code="criterion_without_points")
    elif not fits_step(points=criterion.max_points, step=step):
        add(code="criterion_off_step")
    for number, level in enumerate(criterion.levels):
        if level.points > criterion.max_points:
            add(code="level_above_maximum", points=level.points, level=number)
        elif not fits_step(points=level.points, step=step):
            add(code="level_off_step", points=level.points, level=number)
        if not level.when.strip():
            add(code="level_without_description", points=level.points, level=number)
    return found


def _mistake_problems(
    mistake: Mistake, index: int, step: Decimal, maximum: Decimal | None
) -> list[Problem]:
    found: list[Problem] = []

    def add(code: ProblemCode) -> None:
        found.append(
            Problem(
                code=code,
                criterion=mistake.criterion,
                points=mistake.deduction,
                mistake_index=index,
            )
        )

    if maximum is None:
        add(code="mistake_unknown_criterion")
    if not mistake.description.strip():
        add(code="mistake_without_description")
    if mistake.deduction == 0:
        add(code="mistake_without_deduction")
    elif maximum is not None and mistake.deduction > maximum:
        add(code="mistake_above_maximum")
    elif not fits_step(points=mistake.deduction, step=step):
        add(code="mistake_off_step")
    return found
