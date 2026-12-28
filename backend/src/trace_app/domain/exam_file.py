"""The TRACE exam file (M8 step 6): one exam as `<exam code>.trace.zip`, for sharing with
colleagues, archiving and moving to another computer; the digital-exam tool will write it too.

The zip holds `exam.json` (this module's `ExamFile`) and `figures/<sha256>.<ext>`, each figure
named by its content. It never holds student data: no scans, students, answers or grades.

Format version 1. A reader accepts files of its own version and older; fields it doesn't know
are ignored, so a later version may add fields without breaking older readers. A file from a
newer version is refused with a clear message.
"""

import re
from datetime import date
from decimal import Decimal
from typing import Annotated, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from trace_app.domain.figures import NAME_MAX_LENGTH, valid_name
from trace_app.domain.points import PositivePoints, fits_step
from trace_app.domain.rubric import Rubric

FORMAT: Final[str] = "trace-exam"
VERSION: Final[int] = 1
JSON_NAME: Final[str] = "exam.json"
FIGURES_FOLDER: Final[str] = "figures"
SUFFIX: Final[str] = ".trace.zip"

FIGURE_FILE: Final[re.Pattern[str]] = re.compile(pattern=r"[0-9a-f]{64}\.(png|jpg|webp)")
"""A figure's file in the zip: its content's SHA-256 and extension."""

MAX_FILE_BYTES: Final[int] = 100 * 1024 * 1024
"""The zip as uploaded."""
MAX_UNPACKED_BYTES: Final[int] = 200 * 1024 * 1024
"""All its files unpacked, against archives that unpack to far more than they weigh."""
MAX_ENTRIES: Final[int] = 2_000

Text = Annotated[str, StringConstraints(max_length=20_000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class _Part(BaseModel):
    """Unknown fields are ignored (a later version may add some)."""

    model_config = ConfigDict(extra="ignore")


class FigureEntry(_Part):
    name: Annotated[str, StringConstraints(max_length=NAME_MAX_LENGTH)]
    """As placed in the texts: `![…](figure:<name>)`."""
    file: Annotated[str, StringConstraints(pattern=FIGURE_FILE.pattern)]
    """Its picture in `figures/`."""
    pixel_ratio: Literal[1, 2] = 1

    @model_validator(mode="after")
    def _name(self) -> FigureEntry:
        if not valid_name(self.name):
            raise ValueError(f"figure name {self.name!r} isn't valid")
        return self


class ExerciseEntry(_Part):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    title: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    task: Text = ""
    max_points: PositivePoints
    point_step: PositivePoints
    sample_solution: Text = ""
    rubric: Rubric | None = None
    """The newest version (draft or confirmed); it arrives as a draft."""
    figures: list[FigureEntry] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _consistent(self) -> ExerciseEntry:
        if not fits_step(points=Decimal(self.max_points), step=Decimal(self.point_step)):
            raise ValueError(
                f"exercise {self.label}: {self.max_points} points is not a multiple of the "
                f"point step {self.point_step}"
            )
        names: list[str] = [figure.name for figure in self.figures]
        if len(set(names)) != len(names):
            raise ValueError(f"exercise {self.label}: two figures have the same name")
        return self


class FormEntry(_Part):
    label: Annotated[str, StringConstraints(pattern=r"[A-Z]")] | None = None
    """"A", "B", … for a variant; None for a class exam's form."""
    exercises: list[ExerciseEntry] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _labels(self) -> FormEntry:
        labels: list[str] = [exercise.label.casefold() for exercise in self.exercises]
        if len(set(labels)) != len(labels):
            raise ValueError("two exercises of a form have the same label")
        return self


class ExamEntry(_Part):
    title: Short
    exam_date: date
    language: Literal["de", "en"]
    exam_code: str = ""
    """Only for people's eyes: an imported exam gets a code suggested for its course."""
    mode: Literal["class", "variants"]
    settings: dict[str, object] = Field(default_factory=dict)
    """As in `ExamSettings`; missing fields get today's defaults."""
    grade_scale: dict[str, object] = Field(default_factory=dict)
    forms: list[FormEntry] = Field(min_length=1, max_length=26)

    @model_validator(mode="after")
    def _forms(self) -> ExamEntry:
        labels: list[str | None] = [form.label for form in self.forms]
        if self.mode == "class" and labels != [None]:
            raise ValueError("a class exam has exactly one form, without a label")
        if self.mode == "variants" and (None in labels or len(set(labels)) != len(labels)):
            raise ValueError("every variant needs its own letter")
        return self


class ExamFile(_Part):
    format: Literal["trace-exam"]
    version: Annotated[int, Field(ge=1)]
    exported_at: str = ""
    trace_version: str = ""
    """Of the TRACE that wrote it; for people looking into the file."""
    exam: ExamEntry
