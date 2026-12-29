"""The veto file (spec §8.1): which exercises a student contests and why. Their report makes it
(reports/templates/report.js) and TRACE reads it again. Any change to it needs a new version.

It names the student only by the report's token.
"""

from typing import Annotated, Final, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

FORMAT: Final = "trace-veto"
VERSION: Final = 1

MIN_REASON_LETTERS: Final[int] = 10
"""Letters and digits, so "-" or "..." isn't a reason."""
MAX_REASON_LENGTH: Final[int] = 1000

PREVIEW_TOKEN: Final = "preview"
"""In reports not released yet: a file made to try the form out belongs to nobody."""


def is_reason(text: str) -> bool:
    return sum(c.isalnum() for c in text) >= MIN_REASON_LETTERS


def _reason(text: str) -> str:
    if not is_reason(text):
        raise ValueError(f"a reason has at least {MIN_REASON_LETTERS} letters or digits")
    return text


class _Shape(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ContestedExercise(_Shape):
    exercise_id: Annotated[str, Field(pattern=r"^[0-9]+$", max_length=18)]
    exercise_label: str
    """Only for people reading the file; the id counts."""
    reason: Annotated[str, Field(max_length=MAX_REASON_LENGTH), AfterValidator(_reason)]


class VetoFile(_Shape):
    format: Literal["trace-veto"]
    version: Literal[1]
    exam_code: str
    report_token: str
    created_at: AwareDatetime
    """By the clock of the student's device."""
    items: Annotated[list[ContestedExercise], Field(min_length=1, max_length=100)]
