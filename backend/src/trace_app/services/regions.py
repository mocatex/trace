"""Use cases for regions: the template of each form, drawn on a scanned copy (M5 step 2).

The editor saves a form's template as a whole after every change, as the page strip does;
Undo sends the template from before. Regions that stay keep their id, so the copies' own
replacements of them stay too (step 4).

Regions change while the scans are open: after "Start scans", until grading, while class
and module are active (`check_scans_open`).
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exam, ExamForm
from trace_app.db.models.region import Region
from trace_app.domain.regions import Rect, RegionKind
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import get_exam
from trace_app.services.scans import check_scans_open


@dataclass(frozen=True)
class TemplateRegion:
    """A template region as the editor sends it: `id` None for a new one."""

    id: int | None
    kind: RegionKind
    exercise_id: int | None
    """The answer's exercise; None for a mask."""
    page: int
    rect: Rect


def get_regions(session: Session, exam_id: int) -> list[Region]:
    """The template regions of every form of the exam, by form, page and id."""
    exam: Exam = get_exam(session, exam_id)  # 404
    return list(
        session.scalars(
            statement=select(Region)
            .where(
                Region.form_id.in_([form.id for form in exam.forms]),
                Region.submission_id.is_(None),
            )
            .order_by(Region.form_id, Region.page, Region.id)
        )
    )


def save_template(session: Session, form_id: int, regions: Sequence[TemplateRegion]) -> int:
    """The form's template as the editor has it now: regions with an id are changed (they
    keep it), new ones added, the missing ones deleted (with the copies' replacements of
    them). Returns the exam's id.

    409 `regions_changed` when a region was deleted meanwhile (reload), `regions_need_scans`
    before the first upload, `region_page_outside` for a page after the copies' last,
    `region_exercise_unknown` for an exercise of another form.
    """
    form: ExamForm | None = session.get(entity=ExamForm, ident=form_id)
    if form is None:
        raise NotFoundError(what="form", id=form_id)
    exam: Exam = get_exam(session, form.exam_id)
    check_scans_open(session, exam)  # 409 scans_not_started, exam_locked, …_archived
    _check(exam, form, regions)

    stored: dict[int, Region] = {
        region.id: region
        for region in session.scalars(
            statement=select(Region).where(
                Region.form_id == form.id, Region.submission_id.is_(None)
            )
        )
    }
    unknown: list[int] = [r.id for r in regions if r.id is not None and r.id not in stored]
    given: Counter[int] = Counter(r.id for r in regions if r.id is not None)
    repeated: list[int] = [region_id for region_id, n in given.items() if n > 1]
    if unknown or repeated:
        raise ConflictError(
            code="regions_changed",
            message="The regions were changed meanwhile: reload them",
            ids=unknown or repeated,
        )

    added = changed = 0
    for wanted in regions:
        row: Region | None = stored.pop(wanted.id) if wanted.id is not None else None
        if row is None:
            session.add(instance=_new_row(form, wanted))
            added += 1
        elif _assign(row, wanted):
            changed += 1
    for gone in stored.values():
        session.delete(instance=gone)  # the copies' replacements go with it (database)
    if added or changed or stored:
        audit.record(
            session,
            entity=form,
            action="regions_saved",
            payload={"added": added, "changed": changed, "deleted": len(stored)},
        )
    session.commit()
    return exam.id


def _check(exam: Exam, form: ExamForm, regions: Sequence[TemplateRegion]) -> None:
    per_copy: int | None = exam.pages_per_copy
    if per_copy is None:
        raise ConflictError(
            code="regions_need_scans",
            message="Upload scans first: regions are drawn on a scanned copy",
            ids=[exam.id],
        )
    outside: list[int] = sorted({r.page for r in regions if r.page > per_copy})
    if outside:
        raise ConflictError(
            code="region_page_outside",
            message=f"A copy has {per_copy} pages: no template region on page {outside[0]}",
            ids=outside,
        )
    exercises: set[int] = {exercise.id for exercise in form.exercises}
    foreign: list[int] = sorted(
        {r.exercise_id for r in regions if r.exercise_id is not None} - exercises
    )
    if foreign:
        raise ConflictError(
            code="region_exercise_unknown",
            message="An answer region names an exercise of another form",
            ids=foreign,
        )


def _new_row(form: ExamForm, wanted: TemplateRegion) -> Region:
    row = Region(form=form, submission_id=None, replaces_id=None)
    _assign(row, wanted)
    return row


def _assign(row: Region, wanted: TemplateRegion) -> bool:
    """Puts the wanted values into the row; whether anything changed."""
    values: dict[str, object] = {
        "kind": wanted.kind,
        "exercise_id": wanted.exercise_id,
        "page": wanted.page,
        "x": wanted.rect.x,
        "y": wanted.rect.y,
        "width": wanted.rect.width,
        "height": wanted.rect.height,
    }
    different: bool = any(getattr(row, name, None) != value for name, value in values.items())
    for name, value in values.items():
        setattr(row, name, value)
    return different
