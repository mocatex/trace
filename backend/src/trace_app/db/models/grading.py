"""What grading leaves behind (spec §4.5, §7): every AI call, and every answer's result.

Both are never changed (triggers, migration 0023): a later run, a re-run or the teacher's
own grade adds a row. A graded copy whose pages or variant change after going back to the
scans loses its grades (the teacher confirms that first, services/graded_copies.py); the
calls stay, with the pseudonyms they sent.
"""

from decimal import Decimal
from typing import override

from sqlalchemy import JSON, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.domain.json import JSONObject

CALL_PURPOSES: tuple[str, ...] = (
    "grade",
    "cohort",
    "rubric_draft",
    "exam_import",
    "exam_import_draft",
    "evaluation",
)
CALL_STATUSES: tuple[str, ...] = ("ok", "invalid", "error")
GRADE_OUTCOMES: tuple[str, ...] = ("graded", "blank", "failed")


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class LLMCall(Base):
    """One request to the AI and what came back, stored as soon as it returns: for
    reproducibility, cost, and proof of what was sent (only pseudonyms, never names)."""

    __tablename__ = "llm_call"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint(_one_of("purpose", CALL_PURPOSES), name="purpose"),
        CheckConstraint(_one_of("status", CALL_STATUSES), name="status"),
        CheckConstraint("attempt >= 1", name="attempt"),
    )

    exam_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam.id", ondelete="CASCADE"), index=True
    )
    exercise_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE"), index=True
    )
    rubric_version_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="rubric_version.id", ondelete="CASCADE")
    )
    purpose: Mapped[str]
    """"grade" (pass 1) for now; the cohort pass, rubric drafts, the exam import and
    evaluation runs come later."""
    backend: Mapped[str]
    """"fake", "cli" or "api"."""
    model: Mapped[str | None]
    """As the backend reported it; None if the call failed before an answer."""
    prompt_version: Mapped[str]
    """e.g. "grade_v1": the prompt file under llm/prompts/."""
    attempt: Mapped[int] = mapped_column(default=1)
    """2: the second try, with the problems of the first in the prompt."""
    pseudonyms: Mapped[list[str]] = mapped_column(JSON, default=list)
    """Every pseudonym the request sent."""
    request: Mapped[JSONObject] = mapped_column(JSON)
    """`GradeRequest.record()`: every text in full, each picture by its checksum and size."""
    response_raw: Mapped[str | None]
    """The AI's answer as it came; None if there was none."""
    usage: Mapped[JSONObject | None] = mapped_column(JSON)
    """Tokens (and cost, where the backend says) of the call."""
    status: Mapped[str]
    """"ok": a result that passed the checks; "invalid": one that didn't (`error` says why);
    "error": no result (timeout, refusal, broken response)."""
    error: Mapped[str | None]
    duration_ms: Mapped[int | None]

    @override
    def audit_exam_id(self) -> int | None:
        return self.exam_id


class AIGrade(Base):
    """One answer's result from a grading run: the AI's points and feedback, or 0 points for a
    blank answer (no call), or no points and a flag when there's no usable result (graded by
    hand in the review).

    Current while `rubric_version_id` is the exercise's confirmed rubric and `input_version`
    what the answer is now (services/grading.py); else stale, and graded again by the next
    run."""

    __tablename__ = "ai_grade"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint(_one_of("outcome", GRADE_OUTCOMES), name="outcome"),
        CheckConstraint("(outcome = 'failed') = (points IS NULL)", name="points_unless_failed"),
        CheckConstraint("outcome != 'blank' OR (points = 0 AND llm_call_id IS NULL)", name="blank"),
        CheckConstraint("outcome != 'graded' OR llm_call_id IS NOT NULL", name="graded_by_call"),
        CheckConstraint("run_index >= 1", name="run_index"),
    )

    answer_sheet_id: Mapped[int] = mapped_column(
        ForeignKey(column="answer_sheet.id", ondelete="CASCADE"), index=True
    )
    llm_call_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="llm_call.id", ondelete="CASCADE"), index=True
    )
    """The call whose result this is (the last one, for a failed answer); None for a blank
    answer, or one whose picture couldn't be cut."""
    rubric_version_id: Mapped[int] = mapped_column(
        ForeignKey(column="rubric_version.id", ondelete="CASCADE")
    )
    input_version: Mapped[str]
    """What was graded: the answer's pictures and whether it was blank."""
    run_index: Mapped[int] = mapped_column(default=1)
    """1: pass 1; 2: the second run of double grading (M10)."""
    outcome: Mapped[str]
    """"graded", "blank" or "failed" (no usable result: graded by hand)."""
    points: Mapped[Decimal | None]
    transcription: Mapped[str] = mapped_column(default="")
    breakdown: Mapped[list[JSONObject]] = mapped_column(JSON, default=list)
    """Per criterion, in the rubric's order: {"criterion_id", "points", "comment"}."""
    feedback: Mapped[str] = mapped_column(default="")
    flags: Mapped[list[JSONObject]] = mapped_column(JSON, default=list)
    """{"type", "reason", "region_hint"}: why the teacher should look at it."""
    teacher_context: Mapped[str | None]
    """A re-run's added context (M10)."""

    answer_sheet: Mapped[AnswerSheet] = relationship()

    @override
    def audit_exam_id(self) -> int | None:
        return self.answer_sheet.audit_exam_id()
