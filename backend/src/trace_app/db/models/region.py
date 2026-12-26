"""Regions: where an exercise's answer is on a copy's pages, and what is hidden from the AI
(domain/regions.py has the rules)."""

from typing import override

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base, UpdatedAtMixin
from trace_app.db.models.exam import ExamForm
from trace_app.domain.regions import Area, Rect, RegionKind

KINDS: dict[str, RegionKind] = {"answer": "answer", "mask": "mask", "name": "name"}


class Region(UpdatedAtMixin, Base):
    """A rectangle on one page of a copy: an exercise's answer (`answer`), something the AI
    must not see (`mask`), or the name box (`name`: hidden like a mask, and used to match the
    copy with a student; at most one per form, see services/regions.py).

    Without `submission_id` it belongs to the form's template and applies to every copy of
    the form. With one, it's that copy's own: it replaces a template region for the copy
    (`replaces_id`), or adds one (an answer on an extra sheet, a name in the margin).

    Coordinates are fractions of the page as shown (after its rotation), from the top left.
    """

    __tablename__ = "region"
    __table_args__: tuple[CheckConstraint | Index, ...] = (
        CheckConstraint("kind IN ('answer', 'mask', 'name')", name="kind"),
        CheckConstraint(
            "(kind = 'answer') = (exercise_id IS NOT NULL)", name="exercise_for_answers_only"
        ),
        CheckConstraint(
            "replaces_id IS NULL OR submission_id IS NOT NULL", name="replaces_for_copies_only"
        ),
        CheckConstraint("page >= 1", name="page"),
        # A little room for rounding, as in domain/regions.py.
        CheckConstraint(
            "x >= 0 AND y >= 0 AND width > 0 AND height > 0"
            " AND x + width <= 1.000001 AND y + height <= 1.000001",
            name="on_the_page",
        ),
        Index(
            "uq_region_one_replacement",
            "submission_id",
            "replaces_id",
            unique=True,
            sqlite_where=text("replaces_id IS NOT NULL"),
        ),
    )

    form_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam_form.id", ondelete="CASCADE"), index=True
    )
    submission_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="submission.id", ondelete="CASCADE"), index=True
    )
    """None: the form's template. Else the copy whose own region it is."""
    replaces_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="region.id", ondelete="CASCADE"), index=True
    )
    """The template region this copy's region replaces; None for an extra region. Deleting
    the template region deletes its replacements."""
    exercise_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE"), index=True
    )
    """The answer's exercise; None for a mask or the name box."""
    kind: Mapped[str]
    page: Mapped[int]
    """The page's place in the copy: 1, 2, …; set-aside pages don't count."""
    x: Mapped[float] = mapped_column(Float)
    y: Mapped[float] = mapped_column(Float)
    width: Mapped[float] = mapped_column(Float)
    height: Mapped[float] = mapped_column(Float)

    form: Mapped[ExamForm] = relationship()

    @property
    def rect(self) -> Rect:
        return Rect(x=self.x, y=self.y, width=self.width, height=self.height)

    def area(self) -> Area:
        kind: RegionKind = KINDS.get(self.kind, "mask")  # the CHECK allows no other
        return Area(
            id=self.id,
            kind=kind,
            exercise_id=self.exercise_id,
            page=self.page,
            rect=self.rect,
            replaces_id=self.replaces_id,
        )

    @override
    def audit_class_id(self) -> int | None:
        return self.form.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.form.audit_exam_id()
