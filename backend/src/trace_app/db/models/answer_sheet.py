"""Answer sheets: one per copy and exercise, named by its pseudonym in every AI request."""

from typing import override

from sqlalchemy import CheckConstraint, Float, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base
from trace_app.db.models.exam import Exercise
from trace_app.db.models.scan import Submission


class AnswerSheet(Base):
    """One copy's answer to one exercise of its form.

    Created as soon as the copy exists and its variant is known (services/answer_sheets.py);
    goes with its copy. An image answer is cut from the copy's pages by its regions whenever
    it's shown or sent: nothing of it is stored here, only how much is written in it
    (services/blanks.py).
    """

    __tablename__ = "answer_sheet"
    __table_args__: tuple[CheckConstraint | UniqueConstraint, ...] = (
        CheckConstraint("content_type IN ('image', 'text')", name="content_type"),
        CheckConstraint("content_type = 'text' OR text IS NULL", name="text_for_text_only"),
        UniqueConstraint("submission_id", "exercise_id"),  # one per copy and exercise
        CheckConstraint("(ink IS NULL) = (ink_version IS NULL)", name="ink_measured"),
    )

    submission_id: Mapped[int] = mapped_column(
        ForeignKey(column="submission.id", ondelete="CASCADE"), index=True
    )
    exercise_id: Mapped[int] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE"), index=True
    )
    pseudonym: Mapped[str] = mapped_column(unique=True)
    """Random, e.g. "K7M2-Q9XD" (domain/pseudonyms.py): the only name of the answer in an AI
    request. Never changes."""
    content_type: Mapped[str] = mapped_column(default="image")
    """"image": cut from scanned pages; "text": typed in a digital exam (step 6)."""
    text: Mapped[str | None]
    """The typed answer of a digital exam."""
    teacher_note: Mapped[str | None] = mapped_column(default=None)
    """The teacher's note about this answer (e.g. "the student wrote x = 5, not x = 3"): added to
    every grading call of it until removed (services/teacher_notes.py). Never a name."""
    is_blank: Mapped[bool] = mapped_column(default=False)
    """Not sent to the AI; 0 points and a `blank` flag. The teacher's `blank_choice` if made,
    else whether its `ink` is below ingestion/blank.py's BLANK_INK. As current as `ink`:
    services/blanks.py measures again before it's used."""
    ink: Mapped[float | None] = mapped_column(Float)
    """mm² of ink written inside the answer's regions (ingestion/blank.py), or None while it
    can't be measured: no region yet, a page the copy lacks, a typed answer."""
    ink_version: Mapped[str | None]
    """What `ink` was measured on (pages, their turns, regions, masks, method): measured again
    when that changes."""
    blank_choice: Mapped[bool | None]
    """The teacher's choice, kept whatever TRACE measures: True blank, False not blank;
    None while TRACE decides."""

    submission: Mapped[Submission] = relationship()
    exercise: Mapped[Exercise] = relationship()

    @override
    def audit_class_id(self) -> int | None:
        return self.exercise.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.submission.exam_id
