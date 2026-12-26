"""Per-exam settings (spec §4.1, §4.5, §4.10), stored as JSON on the exam.

A new exam copies the defaults from the Settings page ("Defaults for new exams"); changing
a default never changes existing exams. The language is not among them: a new exam takes
the language of the exam created last.
"""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from trace_app.domain.points import PositivePoints

Language = Literal["de", "en"]
"""The exam's language; the AI writes its feedback in it."""


Address = Literal["sie", "du"]
"""How the AI's feedback addresses the students of a German exam (English exams say "you")."""


def as_language(value: str) -> Language:
    """A language as stored in the database ("de" or "en", a check constraint makes sure)."""
    return "en" if value == "en" else "de"


class ExamSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    review_sample_percent: int = Field(default=5, ge=0, le=100)
    """Share of the unflagged answers reviewed at random (rounded up, at least 1)."""
    show_sample_solution: bool = False
    """Whether reports show the sample solution."""
    cohort_pass: bool = True
    calibration: bool = False
    double_grading: bool = False
    double_grading_threshold: PositivePoints = Decimal(1)
    """Point difference between the two runs that raises a `run_disagreement` flag."""
    point_step: PositivePoints = Decimal("0.5")
    """The point step new exercises of this exam start with."""
    address: Address = "sie"
    """German exams: the feedback says "Sie" or "du" to the student."""


class GradeScaleSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["swiss"] = "swiss"
    points_for_top_mark: PositivePoints | None = None
    """None: the form's total. Lower: that many points and more give the top mark."""
