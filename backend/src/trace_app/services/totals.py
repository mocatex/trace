"""Each copy's total and mark (spec §4.9), from the answers' results: the teacher's own points,
else the AI's."""

from dataclasses import dataclass
from decimal import Decimal

from trace_app.db.models.exam import Exam
from trace_app.domain.exam_settings import GradeScaleSettings
from trace_app.domain.marks import GradeScale, SwissScale
from trace_app.services.grading_results import AnswerResult


@dataclass(frozen=True)
class CopyTotal:
    copy_id: int
    points: Decimal
    """Of the answers that have a result; the missing ones left out."""
    max_points: Decimal
    """The total of the copy's variant."""
    missing: int
    """Answers without a result that counts: graded by hand still to do, or out of date."""
    mark: Decimal | None
    """None while something is missing."""


def exam_scale(exam: Exam, total: Decimal) -> GradeScale:
    """The exam's scale for a variant with this total: its points for the top mark, or the
    total."""
    settings = GradeScaleSettings.model_validate(obj=exam.grade_scale)
    return SwissScale(points_for_top_mark=settings.points_for_top_mark or total)


def counting_points(result: AnswerResult) -> Decimal | None:
    """The points that count now: never an AI grade that is out of date."""
    if result.own is not None or result.state in ("graded", "blank"):
        return result.points
    return None


def copy_totals(exam: Exam, answers: dict[int, list[AnswerResult]]) -> list[CopyTotal]:
    """Every copy's total, by copy number. `answers` by exercise, as `answers_by_exercise`."""
    max_points: dict[int, Decimal] = {e.id: e.max_points for f in exam.forms for e in f.exercises}
    by_copy: dict[int, list[AnswerResult]] = {}
    for result in sorted((r for of in answers.values() for r in of), key=lambda r: r.copy_number):
        by_copy.setdefault(result.answer.sheet.submission_id, []).append(result)
    totals: list[CopyTotal] = []
    for copy_id, results in by_copy.items():
        given: list[Decimal] = [p for r in results if (p := counting_points(r)) is not None]
        points: Decimal = sum(given, start=Decimal(0))
        total: Decimal = sum(
            (max_points[r.answer.sheet.exercise_id] for r in results), start=Decimal(0)
        )
        missing: int = len(results) - len(given)
        totals.append(
            CopyTotal(
                copy_id=copy_id,
                points=points,
                max_points=total,
                missing=missing,
                mark=exam_scale(exam, total).mark(points) if missing == 0 else None,
            )
        )
    return totals
