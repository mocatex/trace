"""Answer sheets: one per copy and exercise, named by its pseudonym in every AI request."""

from typing import override

from sqlalchemy import CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base
from trace_app.db.models.exam import Exercise
from trace_app.db.models.scan import Submission


class AnswerSheet(Base):
    """One copy's answer to one exercise of its form.

    Created as soon as the copy exists and its variant is known (services/answer_sheets.py);
    goes with its copy. An image answer is cut from the copy's pages by its regions whenever
    it's shown or sent: nothing of it is stored here.
    """

    __tablename__ = "answer_sheet"
    __table_args__: tuple[CheckConstraint | UniqueConstraint, ...] = (
        CheckConstraint("content_type IN ('image', 'text')", name="content_type"),
        CheckConstraint("content_type = 'text' OR text IS NULL", name="text_for_text_only"),
        UniqueConstraint("submission_id", "exercise_id"),  # one per copy and exercise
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
    is_blank: Mapped[bool] = mapped_column(default=False)
    """Almost no ink (step 5): not sent to the AI; 0 points and a `blank` flag."""

    submission: Mapped[Submission] = relationship()
    exercise: Mapped[Exercise] = relationship()

    @override
    def audit_class_id(self) -> int | None:
        return self.exercise.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.submission.exam_id
