"""Scans: the uploaded PDFs, their pages, and the copies (one per student) made from them."""

from typing import TYPE_CHECKING, override

from sqlalchemy import CheckConstraint, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base
from trace_app.db.models.exam import Exam, ExamForm
from trace_app.db.models.job import Job
from trace_app.db.models.school_class import Student
from trace_app.domain.jobs import FINISHED, JobStatus
from trace_app.domain.scans import UploadStatus

if TYPE_CHECKING:
    from trace_app.db.models.report import Report


class Upload(Base):
    """One uploaded PDF: a class stack, or the copy of one student.

    Its file is kept as uploaded (storage/scan_files.py). A job renders its pages; then they
    are split into copies (`split_method` is set from then on).
    """

    __tablename__ = "upload"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint("kind IN ('stack', 'per_student')", name="kind"),
        CheckConstraint(
            "split_method IN ('first_pages', 'page_count', 'file')", name="split_method"
        ),
        CheckConstraint("page_count > 0", name="page_count"),
    )

    exam_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam.id", ondelete="CASCADE"), index=True
    )
    form_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="exam_form.id", ondelete="SET NULL"), index=True
    )
    """The variant its copies are; None: a mixed stack (the variant is chosen per copy)."""
    kind: Mapped[str]
    """"stack": a whole class, split into copies; "per_student": one student's copy."""
    original_name: Mapped[str]
    """The file's name, only shown to the teacher: never in file paths or sent to the AI."""
    file_name: Mapped[str | None]
    """The name of its file in scans/<exam code>/, made from `original_name` (`free_name` in
    storage/scan_files.py). None only in databases from before M15, until TRACE's next start."""
    page_count: Mapped[int]
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="job.id", ondelete="SET NULL"), index=True
    )
    """The job that renders it."""
    split_method: Mapped[str | None]
    """How its pages became copies: "first_pages" (a copy starts at every page 1),
    "page_count" (by the exam's pages per copy), "file" (one copy per file). None while the
    pages are being rendered."""
    arranged_by_hand: Mapped[bool] = mapped_column(default=False)
    """The teacher changed its copies in the page strip: a new number of pages per copy
    doesn't split it again."""

    exam: Mapped[Exam] = relationship()
    form: Mapped[ExamForm | None] = relationship()
    job: Mapped[Job | None] = relationship()
    pages: Mapped[list[Page]] = relationship(
        back_populates="upload",
        order_by="Page.source_index",
        cascade="all, delete-orphan",
        passive_deletes=True,  # the database deletes them (ON DELETE CASCADE)
    )

    @property
    def status(self) -> UploadStatus:
        if self.split_method is not None:
            return UploadStatus.READY
        if self.job is not None and JobStatus(self.job.status) not in FINISHED:
            return UploadStatus.PROCESSING
        return UploadStatus.STOPPED

    @override
    def audit_class_id(self) -> int | None:
        return self.exam.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.exam_id


class Submission(Base):
    """One student's copy: the pages they handed in, in order. Its student is matched in the
    Students step."""

    __tablename__ = "submission"
    __table_args__: tuple[Index, ...] = (
        Index(
            "uq_submission_student",
            "exam_id",
            "student_id",
            unique=True,
            sqlite_where=text("student_id IS NOT NULL"),
        ),
    )

    exam_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam.id", ondelete="CASCADE"), index=True
    )
    form_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="exam_form.id", ondelete="SET NULL"), index=True
    )
    """Its variant; None while undecided (from a mixed stack)."""
    student_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="student.id", ondelete="RESTRICT"), index=True
    )
    """Whose copy it is; None until matched. Each student at most once per exam. A student
    with a copy can't be deleted (they can be marked as left)."""
    student_by_reader: Mapped[bool] = mapped_column(default=False)
    """The student was filled in by the name reader, as a sure match, and the teacher hasn't
    changed it since."""

    student: Mapped[Student | None] = relationship()
    pages: Mapped[list[Page]] = relationship(
        back_populates="submission", order_by="[Page.position, Page.id]"
    )
    reports: Mapped[list[Report]] = relationship(
        back_populates="submission",
        lazy="selectin",  # all copies' at once: `released` is asked for everywhere
        passive_deletes=True,  # the database deletes them (ON DELETE CASCADE)
    )

    @property
    def released(self) -> bool:
        """The student has their result: nothing of the copy changes any more
        (services/released.py)."""
        return bool(self.reports)


class Page(Base):
    """One page of an upload. It keeps its place in the exam's page strip (`position`), and
    belongs to a copy unless it's set aside (e.g. the empty back of a duplex scan).

    The image is stored as scanned; `rotation` is applied when it's shown or cut.
    """

    __tablename__ = "page"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint("rotation IN (0, 90, 180, 270)", name="rotation"),
        CheckConstraint("source_index >= 0", name="source_index"),
    )

    exam_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam.id", ondelete="CASCADE"), index=True
    )
    upload_id: Mapped[int] = mapped_column(
        ForeignKey(column="upload.id", ondelete="CASCADE"), index=True
    )
    submission_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="submission.id", ondelete="SET NULL"), index=True
    )
    """None: set aside, or not split into copies yet."""
    source_index: Mapped[int]
    """Its page in the uploaded PDF, from 0."""
    position: Mapped[int]
    """Its place in the exam's page strip (all uploads, in order)."""
    rotation: Mapped[int] = mapped_column(default=0)
    """Degrees clockwise."""
    width: Mapped[int | None]
    """Pixels, as rendered; None until the page is rendered."""
    height: Mapped[int | None]
    empty: Mapped[bool] = mapped_column(default=False)
    """Found empty when rendered (no print, no writing)."""
    set_aside: Mapped[bool] = mapped_column(default=False)
    """Part of no copy: empty pages; shown greyed in the strip, to bring back if needed."""
    auto_rotated: Mapped[bool] = mapped_column(default=False)
    """TRACE turned it (it lay upside down): shown for the teacher to check."""

    upload: Mapped[Upload] = relationship(back_populates="pages")
    submission: Mapped[Submission | None] = relationship(back_populates="pages")

    @property
    def rendered(self) -> bool:
        return self.width is not None
