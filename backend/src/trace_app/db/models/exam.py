"""Exams and what they consist of: forms, exercises, rubric versions."""

import secrets
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, override

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    UniqueConstraint,
    false,
    inspect,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Archivable, Base, Trashable, UpdatedAtMixin
from trace_app.db.models.course import Course
from trace_app.domain.exam_settings import as_language
from trace_app.domain.figures import EXTENSION_OF
from trace_app.domain.json import JSONObject
from trace_app.domain.markdown import figure_names, plain_start
from trace_app.domain.review import SEEDS
from trace_app.domain.rubric import Problem, Rubric, new_rubric, problems

if TYPE_CHECKING:
    from trace_app.db.models.calibration import CalibrationExample
    from trace_app.db.models.scan import Submission, Upload


class Exam(UpdatedAtMixin, Trashable, Archivable):
    """An assessment within one course, e.g. "Test 1" of INF23a · m319 · 2026/27.

    A course with exams can't be deleted (`ON DELETE RESTRICT`), and only its term can
    change. Archived exams are read-only; their marks still count.

    Settings and grade scale are JSON, checked by domain/exam_settings.py.
    """

    __tablename__ = "exam"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint("language IN ('de', 'en')", name="language"),
        CheckConstraint("weight >= 0", name="weight"),
        CheckConstraint("mode IN ('class', 'variants')", name="mode"),
        CheckConstraint(
            "status IN ('setup', 'ingest', 'grading', 'review', 'released', 'final')",
            name="status",
        ),
    )

    course_id: Mapped[int] = mapped_column(
        ForeignKey(column="course.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str]
    exam_date: Mapped[date]
    language: Mapped[str]
    """"de" or "en": the AI writes its feedback in this language."""
    exam_code: Mapped[str] = mapped_column(unique=True)
    """In capitals, e.g. "M319-INF23A-01"; its forms' marker codes are built from it."""
    mode: Mapped[str]
    """"class": one form for everyone; "variants": one form per group (A, B, …)."""
    status: Mapped[str] = mapped_column(default="setup")
    """See domain/exam_status.py."""
    is_evaluation: Mapped[bool] = mapped_column(default=False, server_default=false())
    """A past exam the teacher graded by hand, to measure how well the AI grades (M9): its
    AI grades are compared with the teacher's points, and it never produces reports. Can
    change until grading starts."""
    settings: Mapped[JSONObject] = mapped_column(JSON)
    grade_scale: Mapped[JSONObject] = mapped_column(JSON)
    copied_from_exam_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="exam.id", ondelete="SET NULL"), index=True
    )
    """The exam this one was copied from ("Copy exam to another course"); forgotten (NULL)
    when that exam is deleted."""
    pages_per_copy: Mapped[int | None]
    """How many pages one student's copy has, as printed: set at the first upload; a class
    stack is split by it when its pages 1 can't be told apart, and copies with another count
    get a warning."""

    review_seed: Mapped[int] = mapped_column(
        default=lambda: secrets.randbelow(SEEDS), server_default="0"
    )
    """Draws the random sample of the review set (domain/review.py); never changes."""
    report_message: Mapped[str] = mapped_column(default="", server_default="")
    """From the teacher to the class, on top of every student report; empty: none."""
    hand_in_hint: Mapped[str] = mapped_column(default="", server_default="")
    """Where students hand their veto file in; empty: the default text (reports/texts.py)."""

    weight: Mapped[Decimal] = mapped_column(default=Decimal(1), server_default="1")
    """How much its mark counts for the module mark, next to the course's other exams; 0: not
    at all. Can change at any time: it's about the course, not about the exam's results."""

    course: Mapped[Course] = relationship()
    copied_from: Mapped[Exam | None] = relationship(remote_side="Exam.id")
    forms: Mapped[list[ExamForm]] = relationship(
        back_populates="exam",
        order_by="ExamForm.id",
        cascade="all, delete-orphan",
        passive_deletes=True,  # the database deletes them (ON DELETE CASCADE)
    )

    @property
    def forms_in_use(self) -> list[ExamForm]:
        """Without the variants still being prepared for a late exam: nobody wrote them yet, so
        neither the gate nor the results wait for them."""
        return [form for form in self.forms if not form.in_preparation]

    @property
    def released(self) -> bool:
        """Reports are out: also while the exam is back at the scans, the grading or the review
        for a late exam."""
        return any(form.released for form in self.forms)

    @property
    def exercise_count(self) -> int:
        """Of all forms together."""
        return sum(len(form.exercises) for form in self.forms)

    @property
    def empty_forms(self) -> int:
        """Forms without exercises: the scans need at least one exercise per form."""
        return sum(not form.exercises for form in self.forms_in_use)

    @property
    def open_rubrics(self) -> int:
        """Exercises whose rubric isn't ready for grading yet."""
        return sum(not e.rubric_ready for form in self.forms_in_use for e in form.exercises)

    @property
    def totals_differ(self) -> bool:
        """Variants must have the same total before grading."""
        return len({form.total for form in self.forms_in_use}) > 1

    @override
    def audit_class_id(self) -> int | None:
        return self.course.class_id

    @override
    def audit_exam_id(self) -> int | None:
        # The event of the exam's own deletion stays with the class; every other event of the
        # exam goes with it.
        return None if inspect(self).was_deleted else self.id


class ExamForm(UpdatedAtMixin, Base):
    """The concrete exam a student writes: the only form of a class exam, or one variant.

    Exercises, rubrics, regions and the marker code belong to a form.
    """

    __tablename__ = "exam_form"
    __table_args__: tuple[UniqueConstraint | CheckConstraint, ...] = (
        UniqueConstraint("exam_id", "label"),
        CheckConstraint("kind IN ('class', 'variant')", name="kind"),
    )

    exam_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam.id", ondelete="CASCADE")
    )  # no own index: the unique constraint starts with exam_id and serves as one
    kind: Mapped[str]
    """"class" (the only form of a class exam) or "variant"."""
    label: Mapped[str | None]
    """"A", "B", … for variants; None for a class exam's form."""
    marker_code: Mapped[str] = mapped_column(unique=True)
    """What its page markers contain: the exam code, plus "-A" for variant A."""
    added_late: Mapped[bool] = mapped_column(default=False, server_default=false())
    """Added for a late exam, after the scans had started (services/late_exams.py)."""

    exam: Mapped[Exam] = relationship(back_populates="forms")
    submissions: Mapped[list[Submission]] = relationship(viewonly=True)
    uploads: Mapped[list[Upload]] = relationship(viewonly=True)
    exercises: Mapped[list[Exercise]] = relationship(
        back_populates="form",
        order_by="(Exercise.position, Exercise.id)",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def total(self) -> Decimal:
        """The form's maximum: the sum of its exercises' (derived, never entered)."""
        return sum((e.max_points for e in self.exercises), start=Decimal(0))

    @property
    def in_preparation(self) -> bool:
        """A late variant without any scan yet: it can still change like in setup, whatever the
        others' state, since no answer refers to it."""
        return self.added_late and not self.submissions and not self.uploads

    @property
    def released(self) -> bool:
        """A student has their report on it: its exercises, rubrics and regions are fixed."""
        return any(copy.released for copy in self.submissions)

    @override
    def audit_class_id(self) -> int | None:
        return self.exam.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.exam_id


class Exercise(UpdatedAtMixin, Base):
    """One gradable task of a form, e.g. "2a". Task and sample solution are Markdown."""

    __tablename__ = "exercise"
    __table_args__: tuple[UniqueConstraint | CheckConstraint, ...] = (
        UniqueConstraint("form_id", "label"),
        CheckConstraint("max_points > 0", name="max_points"),
        CheckConstraint("point_step > 0", name="point_step"),
        CheckConstraint("ai_draft IN ('waiting', 'done', 'failed')", name="ai_draft"),
    )

    form_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam_form.id", ondelete="CASCADE")
    )  # no own index: the unique constraint starts with form_id and serves as one
    position: Mapped[int]
    """Order within the form (1, 2, …)."""
    label: Mapped[str]
    title: Mapped[str | None] = mapped_column(default=None)
    """Optional and short, e.g. "Schleifen"; lists show the start of the task without it."""
    task: Mapped[str] = mapped_column(default="")
    max_points: Mapped[Decimal]
    point_step: Mapped[Decimal]
    """Points are given in multiples of this, e.g. 0.5."""
    sample_solution: Mapped[str] = mapped_column(default="")
    import_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="exercise_import.id", ondelete="SET NULL"), index=True, default=None
    )
    """The AI import that created it (spec §4.1); None for one made by hand."""
    needs_check: Mapped[bool] = mapped_column(default=False)
    """Imported and not opened since: marked "Imported: check"."""
    points_by_ai: Mapped[bool] = mapped_column(default=False)
    """No points were printed, so the AI proposed them: marked until the exercise is edited."""
    ai_draft: Mapped[str | None] = mapped_column(default=None)
    """Pass 2 of its import (rubric draft, sample solution where none is given, checks of
    given ones): "waiting", "done" or "failed"; None for an exercise made by hand."""
    solution_by_ai: Mapped[bool] = mapped_column(default=False)
    """The AI wrote the sample solution, as none was given: marked until it is changed."""

    form: Mapped[ExamForm] = relationship(back_populates="exercises")
    rubric_versions: Mapped[list[RubricVersion]] = relationship(
        back_populates="exercise",
        order_by="RubricVersion.version",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    figures: Mapped[list[Figure]] = relationship(
        back_populates="exercise",
        order_by="Figure.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    notes: Mapped[list[ExerciseNote]] = relationship(
        back_populates="exercise",
        order_by="ExerciseNote.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    calibration_examples: Mapped[list[CalibrationExample]] = relationship(
        order_by="CalibrationExample.id", viewonly=True
    )
    """Answers the teacher grades by hand as worked examples (services/calibration.py)."""

    @property
    def exam_id(self) -> int:
        return self.form.exam_id

    @property
    def placed_figure_names(self) -> set[str]:
        """The figures that task or sample solution show where they want them."""
        return figure_names(text=self.task) | figure_names(text=self.sample_solution)

    @property
    def unplaced_figure_names(self) -> list[str]:
        """Figures no text places: shown at the end of the task."""
        placed: set[str] = self.placed_figure_names
        return [figure.name for figure in self.figures if figure.name not in placed]

    @property
    def task_start(self) -> str:
        """The start of the task as plain text, for lists."""
        return plain_start(text=self.task)

    @property
    def rubric_draft(self) -> RubricVersion | None:
        """The version being edited; at most one."""
        return next((v for v in self.rubric_versions if v.confirmed_at is None), None)

    @property
    def confirmed_rubric(self) -> RubricVersion | None:
        """The latest confirmed version: the one grading uses."""
        return next((v for v in reversed(self.rubric_versions) if v.confirmed_at), None)

    def problems_of(self, version: RubricVersion) -> list[Problem]:
        """What keeps `version` from fitting this exercise's current points."""
        rubric: Rubric = Rubric.model_validate(obj=version.rubric)
        return problems(rubric, max_points=self.max_points, point_step=self.point_step)

    @property
    def rubric_problems(self) -> list[Problem]:
        """Of the draft if there is one, else of the confirmed rubric."""
        shown: RubricVersion | None = self.rubric_draft or self.confirmed_rubric
        return [] if shown is None else self.problems_of(version=shown)

    @property
    def rubric_ready(self) -> bool:
        """Grading can start: a confirmed rubric that fits the exercise's points. A pending
        draft doesn't change that."""
        confirmed: RubricVersion | None = self.confirmed_rubric
        return confirmed is not None and not self.problems_of(version=confirmed)

    @property
    def open_notes(self) -> list[ExerciseNote]:
        """The AI's notes not yet applied or dismissed."""
        return [note for note in self.notes if note.resolution is None]

    @property
    def open_note_count(self) -> int:
        return len(self.open_notes)

    @property
    def has_draft(self) -> bool:
        return self.rubric_draft is not None

    @property
    def rubric_empty(self) -> bool:
        """No confirmed rubric, and the draft is the empty one a new exercise starts with."""
        draft: RubricVersion | None = self.rubric_draft
        empty: Rubric = new_rubric(language=as_language(self.form.exam.language))
        return self.confirmed_rubric is None and (
            draft is None or Rubric.model_validate(obj=draft.rubric) == empty
        )

    @override
    def audit_class_id(self) -> int | None:
        return self.form.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.form.exam_id


class RubricVersion(UpdatedAtMixin, Base):
    """One version of an exercise's rubric (spec §7.2): a draft until confirmed.

    Confirmed versions are never changed (a trigger, migration 0008, refuses it); changing
    a rubric starts the next draft. An exercise has at most one draft. Grading uses the
    exercise's latest confirmed version.
    """

    __tablename__ = "rubric_version"
    __table_args__: tuple[UniqueConstraint | CheckConstraint | Index, ...] = (
        UniqueConstraint("exercise_id", "version"),
        CheckConstraint("origin IN ('structured', 'drafted_from_text', 'imported')", name="origin"),
        Index(
            "uq_rubric_version_one_draft",
            "exercise_id",
            unique=True,
            sqlite_where=text("confirmed_at IS NULL"),
        ),
    )

    exercise_id: Mapped[int] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE")
    )  # no own index: the unique constraint starts with exercise_id and serves as one
    version: Mapped[int]
    """1, 2, … per exercise."""
    rubric: Mapped[JSONObject] = mapped_column(JSON)
    origin: Mapped[str]
    """"structured" (typed in the editor), "drafted_from_text" or "imported" (by the AI)."""
    confirmed_at: Mapped[datetime | None]
    """None while a draft."""

    exercise: Mapped[Exercise] = relationship(back_populates="rubric_versions")

    @override
    def audit_class_id(self) -> int | None:
        return self.exercise.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.exercise.audit_exam_id()


class Figure(UpdatedAtMixin, Base):
    """A picture an exercise's texts show, e.g. an ER diagram (spec §4.1); placed in task or
    sample solution as `![…](figure:<name>)`.

    The file is named by its content (`sha256`, see storage/figure_files.py): figures with
    the same picture share it, e.g. after a variant was copied, and replacing one figure's
    picture never changes another.
    """

    __tablename__ = "figure"
    __table_args__: tuple[UniqueConstraint | CheckConstraint, ...] = (
        UniqueConstraint("exercise_id", "name"),
        CheckConstraint(
            "media_type IN ('image/png', 'image/jpeg', 'image/webp')", name="media_type"
        ),
        CheckConstraint("origin IN ('upload', 'pasted', 'imported')", name="origin"),
        CheckConstraint("width > 0 AND height > 0", name="size"),
        CheckConstraint("pixel_ratio IN (1, 2)", name="pixel_ratio"),
        CheckConstraint(
            "(source_page IS NULL) = (source_box IS NULL) AND "
            "(source_page IS NULL OR source_page >= 1)",
            name="source",
        ),
    )

    exercise_id: Mapped[int] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE")
    )  # no own index: the unique constraint starts with exercise_id and serves as one
    name: Mapped[str]
    """Lowercase letters, digits, - and _ (domain/figures.py), unique within the exercise."""
    sha256: Mapped[str] = mapped_column(index=True)
    """Of the picture; also its file name."""
    media_type: Mapped[str]
    width: Mapped[int]
    """Pixels."""
    height: Mapped[int]
    pixel_ratio: Mapped[int] = mapped_column(default=1)
    """2: a Retina screenshot, shown at half its pixel size."""
    origin: Mapped[str]
    """"upload" (chosen or dropped), "pasted" (from the clipboard) or "imported" (by the AI)."""
    source_page: Mapped[int | None] = mapped_column(default=None)
    """An imported figure cut from a page: that page of its exercise's import (from 1)."""
    source_box: Mapped[JSONObject | None] = mapped_column(JSON, default=None)
    """And the area cut, in fractions of the page: {"left", "top", "right", "bottom"}."""

    exercise: Mapped[Exercise] = relationship(back_populates="figures")

    @property
    def extension(self) -> str:
        return EXTENSION_OF[self.media_type]

    @property
    def file_name(self) -> str:
        return f"{self.sha256}.{self.extension}"

    @property
    def placed(self) -> bool:
        return self.name in self.exercise.placed_figure_names

    @property
    def recuttable(self) -> bool:
        """Cut from a page of its exercise's import, which is still there."""
        return self.source_page is not None and self.exercise.import_id is not None

    @override
    def audit_class_id(self) -> int | None:
        return self.exercise.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.exercise.audit_exam_id()


class ExerciseNote(UpdatedAtMixin, Base):
    """What the AI found when it checked an imported exercise (pass 2 of the import, spec
    §4.1): about its task, its given sample solution or its given marking scheme, in the exam's
    language, with a fix where it suggests one. Open until the teacher applies the fix or
    dismisses the note; both can be undone (`reopen`)."""

    __tablename__ = "exercise_note"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint("about IN ('task', 'solution', 'rubric')", name="about"),
        CheckConstraint("resolution IN ('applied', 'dismissed')", name="resolution"),
    )

    exercise_id: Mapped[int] = mapped_column(
        ForeignKey(column="exercise.id", ondelete="CASCADE"), index=True
    )
    about: Mapped[str]
    text: Mapped[str]
    fix: Mapped[JSONObject | None] = mapped_column(JSON, default=None)
    """The suggested fix: {"sample_solution": Markdown} or {"rubric": a rubric}; None if the
    note only says what's wrong (always for the task)."""
    resolution: Mapped[str | None] = mapped_column(default=None)
    """None while open; "applied" or "dismissed"."""
    previous: Mapped[JSONObject | None] = mapped_column(JSON, default=None)
    """What the fix replaced, in the shape of `fix`, so undoing it brings it back."""

    exercise: Mapped[Exercise] = relationship(back_populates="notes")

    @override
    def audit_class_id(self) -> int | None:
        return self.exercise.audit_class_id()

    @override
    def audit_exam_id(self) -> int | None:
        return self.exercise.audit_exam_id()
