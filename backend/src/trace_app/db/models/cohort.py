"""The cohort pass (spec §4.5, pass 2): one AI call per exercise that sees every answer's
pass-1 result and returns observations and consistency warnings. It never changes points.

A cohort pass is current while the grades it saw are the exercise's current ones
(services/cohort.py); after a re-grade the next run makes a new one, and the old one's
observations stay stored, out of date.
"""

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base

COHORT_OUTCOMES: tuple[str, ...] = ("done", "failed")
OBSERVATION_TYPES: tuple[str, ...] = (
    "common_mistake",
    "ambiguous_question",
    "rubric_gap",
    "consistency",
)


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class CohortPass(Base):
    """One exercise's cohort pass: what it saw and how it went."""

    __tablename__ = "cohort_pass"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint(_one_of("outcome", COHORT_OUTCOMES), name="outcome"),
    )

    exercise_id: Mapped[int] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE"), index=True
    )
    llm_call_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="llm_call.id", ondelete="CASCADE")
    )
    """The call whose result this is (the last one, if both tries failed)."""
    grade_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    """The AI grades it saw: the current result of every answer of the exercise."""
    outcome: Mapped[str]
    """"done", or "failed": no usable result in two tries (no observations)."""

    observations: Mapped[list[CohortObservation]] = relationship(
        back_populates="cohort_pass",
        cascade="all, delete-orphan",
        order_by="CohortObservation.id",
    )


class CohortObservation(Base):
    """What the cohort pass found: an observation for the teacher, or a consistency warning
    about answers that look alike but were graded differently (those answers are flagged)."""

    __tablename__ = "cohort_observation"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint(_one_of("type", OBSERVATION_TYPES), name="type"),
    )

    cohort_pass_id: Mapped[int] = mapped_column(
        ForeignKey(column="cohort_pass.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str]
    """common_mistake, ambiguous_question, rubric_gap; or consistency (a warning)."""
    description: Mapped[str]
    """In the exam's language."""
    pseudonyms: Mapped[list[str]] = mapped_column(JSON, default=list)
    """The answers it is about (a warning: at least two)."""
    acknowledged_at: Mapped[datetime | None]
    """When the teacher acknowledged it in the review (M11)."""

    cohort_pass: Mapped[CohortPass] = relationship(back_populates="observations")
