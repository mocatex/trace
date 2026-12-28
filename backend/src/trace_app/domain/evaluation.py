"""How close the AI's grades come to the teacher's own points (M9 step 2, spec §4.11).

A pair is one answer with both: the teacher's points and a current AI result (graded, or
blank: 0 points). For a set of pairs:

- mean absolute difference: the average of |AI - teacher|, in points;
- share within one point step: of the pairs, how many differ by at most the exercise's point
  step (an exact match counts too);
- bias: the average of AI - teacher; above 0 the AI gives more than the teacher.

Per student, the marks both totals give on the exam's scale, and their difference; only for
students with a pair for every exercise of their variant, since a missing exercise would make
both totals meaningless.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from trace_app.domain.marks import TWO_PLACES, GradeScale

SHARE_PLACES: Decimal = Decimal("0.0001")
"""A share as 0.8333: four places, so a percentage keeps two."""


@dataclass(frozen=True)
class Pair:
    student_id: int
    exercise_id: int
    teacher: Decimal
    ai: Decimal
    point_step: Decimal
    """The exercise's: what counts as "within one point step"."""

    @property
    def difference(self) -> Decimal:
        """AI - teacher: above 0 the AI gave more."""
        return self.ai - self.teacher


@dataclass(frozen=True)
class Metrics:
    pairs: int
    mean_absolute_difference: Decimal | None
    """In points, two places; None without pairs (also for the two below)."""
    within_one_step: Decimal | None
    """A share from 0 to 1, four places."""
    bias: Decimal | None
    """In points, two places: above 0 the AI gives more than the teacher on average."""


@dataclass(frozen=True)
class StudentMarks:
    student_id: int
    teacher_points: Decimal
    ai_points: Decimal
    teacher_mark: Decimal
    ai_mark: Decimal

    @property
    def mark_difference(self) -> Decimal:
        """AI's mark - teacher's mark."""
        return self.ai_mark - self.teacher_mark


def _mean(values: Sequence[Decimal], places: Decimal) -> Decimal:
    return (sum(values, start=Decimal(0)) / len(values)).quantize(
        exp=places, rounding=ROUND_HALF_UP
    )


def metrics(pairs: Sequence[Pair]) -> Metrics:
    if not pairs:
        return Metrics(pairs=0, mean_absolute_difference=None, within_one_step=None, bias=None)
    differences: list[Decimal] = [p.difference for p in pairs]
    within: list[Decimal] = [
        Decimal(1) if abs(p.difference) <= p.point_step else Decimal(0) for p in pairs
    ]
    return Metrics(
        pairs=len(pairs),
        mean_absolute_difference=_mean([abs(d) for d in differences], TWO_PLACES),
        within_one_step=_mean(within, SHARE_PLACES),
        bias=_mean(differences, TWO_PLACES),
    )


def student_marks(
    pairs: Sequence[Pair],
    exercises_of: Mapping[int, frozenset[int]],
    scales: Mapping[int, GradeScale],
) -> list[StudentMarks]:
    """For each student in `exercises_of` (by id: the exercises of their variant) who has a
    pair for every one of them, both totals and both marks on their scale (`scales`, by student
    id). Others are left out. Sorted by student id."""
    by_student: dict[int, dict[int, Pair]] = {}
    for pair in pairs:
        by_student.setdefault(pair.student_id, {})[pair.exercise_id] = pair
    found: list[StudentMarks] = []
    for student_id, expected in sorted(exercises_of.items()):
        given: dict[int, Pair] = by_student.get(student_id, {})
        if not expected or not expected <= given.keys():
            continue
        teacher: Decimal = sum((given[e].teacher for e in expected), start=Decimal(0))
        ai: Decimal = sum((given[e].ai for e in expected), start=Decimal(0))
        scale: GradeScale = scales[student_id]
        found.append(
            StudentMarks(
                student_id=student_id,
                teacher_points=teacher,
                ai_points=ai,
                teacher_mark=scale.mark(teacher),
                ai_mark=scale.mark(ai),
            )
        )
    return found


def mark_metrics(marks: Sequence[StudentMarks]) -> Metrics:
    """The same three numbers for the marks: mean absolute mark difference, share within half a
    mark (as reports round to half marks), and bias in marks."""
    if not marks:
        return Metrics(pairs=0, mean_absolute_difference=None, within_one_step=None, bias=None)
    differences: list[Decimal] = [m.mark_difference for m in marks]
    return Metrics(
        pairs=len(marks),
        mean_absolute_difference=_mean([abs(d) for d in differences], TWO_PLACES),
        within_one_step=_mean(
            [Decimal(1) if abs(d) <= Decimal("0.5") else Decimal(0) for d in differences],
            SHARE_PLACES,
        ),
        bias=_mean(differences, TWO_PLACES),
    )
