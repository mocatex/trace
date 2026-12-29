"""Use cases for regions: the template of each form, drawn on a scanned copy (M5 step 2),
and a copy's own regions (step 4).

The editor saves a form's template, or one copy's own regions, as a whole after every
change, as the page strip does; Undo sends the regions from before. Regions that stay keep
their id, so the copies' own replacements of template regions stay too.

Regions change while the scans are open: after "Start scans", until grading, while class
and module are active (`check_scans_open`).
"""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from trace_app.db.models.exam import Exam, ExamForm
from trace_app.db.models.region import Region
from trace_app.db.models.scan import Page, Submission
from trace_app.domain.regions import Rect, RegionKind
from trace_app.services import audit
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import get_exam
from trace_app.services.released import check_copies_open, check_form_open
from trace_app.services.scans import check_scans_open


@dataclass(frozen=True)
class TemplateRegion:
    """A template region as the editor sends it: `id` None for a new one."""

    id: int | None
    kind: RegionKind
    exercise_id: int | None
    """The answer's exercise; None for a mask or the name box."""
    page: int
    rect: Rect


@dataclass(frozen=True)
class CopyRegion(TemplateRegion):
    """A copy's own region as the editor sends it."""

    replaces_id: int | None
    """The template region it replaces for this copy; None for an extra one."""


def get_regions(session: Session, exam_id: int) -> list[Region]:
    """The regions of every form of the exam: each form's template, then the copies' own;
    by form, copy, page and id."""
    exam: Exam = get_exam(session, exam_id)  # 404
    return list(
        session.scalars(
            statement=select(Region)
            .where(Region.form_id.in_([form.id for form in exam.forms]))
            .order_by(Region.form_id, Region.submission_id, Region.page, Region.id)
        )  # SQLite sorts NULL first: the template before the copies' own
    )


def save_template(session: Session, form_id: int, regions: Sequence[TemplateRegion]) -> int:
    """The form's template as the editor has it now: regions with an id are changed (they
    keep it), new ones added, the missing ones deleted (with the copies' replacements of
    them). Returns the exam's id.

    409 `regions_changed` when a region was deleted meanwhile (reload), `regions_need_scans`
    before the first upload, `region_page_outside` for a page after the copies' last,
    `region_exercise_unknown` for an exercise of another form, `name_box_twice` for a second
    name box.
    """
    form: ExamForm | None = session.get(entity=ExamForm, ident=form_id)
    if form is None:
        raise NotFoundError(what="form", id=form_id)
    exam: Exam = get_exam(session, form.exam_id)
    check_scans_open(session, exam)  # 409 scans_not_started, exam_locked, …_archived
    check_form_open(form)  # 409 form_released: a late copy can have regions of its own
    _check(session, exam, form, regions)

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

    # A deleted template region takes the copies' replacements of it along (database).
    counts: dict[str, int] = _apply(
        session, stored, regions, lambda: Region(form=form, submission_id=None)
    )
    if any(counts.values()):
        audit.record(session, entity=form, action="regions_saved", payload={**counts})
    session.commit()
    return exam.id


def save_copy_regions(session: Session, copy_id: int, regions: Sequence[CopyRegion]) -> int:
    """A copy's own regions as the editor has them now: a template region moved for this
    copy (it replaces it, with the same exercise or as a mask), or an extra one (an answer on
    an extra sheet, a name in the margin). Same rules as `save_template`; returns the exam's
    id.

    409 `copy_variant_unknown` while the copy's variant isn't known, `region_page_outside`
    for a page the copy doesn't have, `region_replacement_differs` for a replacement with
    another exercise (or kind) than its template region, `regions_changed` when a region
    was deleted meanwhile, `name_box_twice` when the copy would have two name boxes (its own
    name box replaces the template's, or is the only one).
    """
    copy: Submission | None = session.get(entity=Submission, ident=copy_id)
    if copy is None:
        raise NotFoundError(what="copy", id=copy_id)
    exam: Exam = get_exam(session, copy.exam_id)
    check_scans_open(session, exam)
    check_copies_open([copy])
    if copy.form_id is None:
        raise ConflictError(
            code="copy_variant_unknown",
            message="Choose the copy's variant first: its regions come from its form",
            ids=[copy.id],
        )
    form: ExamForm = session.get_one(entity=ExamForm, ident=copy.form_id)
    template: dict[int, Region] = {
        region.id: region
        for region in session.scalars(
            statement=select(Region).where(
                Region.form_id == form.id, Region.submission_id.is_(None)
            )
        )
    }
    stored: dict[int, Region] = {
        region.id: region
        for region in session.scalars(
            statement=select(Region).where(Region.submission_id == copy.id)
        )
    }
    _check_copy(copy, form, template, stored, regions)
    counts: dict[str, int] = _apply(
        session, stored, regions, lambda: Region(form=form, submission_id=copy.id)
    )
    if any(counts.values()):
        audit.record(
            session,
            entity=form,
            action="copy_regions_saved",
            payload={"copy_id": copy.id, **counts},
        )
    session.commit()
    return exam.id


def _check_copy(
    copy: Submission,
    form: ExamForm,
    template: dict[int, Region],
    stored: dict[int, Region],
    regions: Sequence[CopyRegion],
) -> None:
    _check_exercises(form, regions)
    pages: int = sum(not page.set_aside for page in copy.pages)
    outside: list[int] = sorted({r.page for r in regions if r.page > pages})
    if outside:
        raise ConflictError(
            code="region_page_outside",
            message=f"The copy has {pages} pages: no region on page {outside[0]}",
            ids=outside,
        )
    replaced: Counter[int] = Counter(r.replaces_id for r in regions if r.replaces_id is not None)
    given: Counter[int] = Counter(r.id for r in regions if r.id is not None)
    stale: list[int] = sorted(
        [r.id for r in regions if r.id is not None and r.id not in stored]
        + [i for i in replaced if i not in template]
        + [i for i, n in [*replaced.items(), *given.items()] if n > 1]
    )
    if stale:
        raise ConflictError(
            code="regions_changed",
            message="The regions were changed meanwhile: reload them",
            ids=stale,
        )
    differing: list[int] = [
        r.replaces_id
        for r in regions
        if r.replaces_id is not None
        and (template[r.replaces_id].kind, template[r.replaces_id].exercise_id)
        != (r.kind, r.exercise_id)
    ]
    if differing:
        raise ConflictError(
            code="region_replacement_differs",
            message="A copy's region that replaces a template region keeps its exercise",
            ids=differing,
        )
    replaced_ids: set[int] = set(replaced)
    names: int = sum(
        1 for region in template.values() if region.kind == "name" and region.id not in replaced_ids
    ) + sum(1 for r in regions if r.kind == "name")
    _check_one_name(names, [r.page for r in regions if r.kind == "name"])


def _check(session: Session, exam: Exam, form: ExamForm, regions: Sequence[TemplateRegion]) -> None:
    per_copy: int | None = exam.pages_per_copy
    if per_copy is None:
        raise ConflictError(
            code="regions_need_scans",
            message="Upload scans first: regions are drawn on a scanned copy",
            ids=[exam.id],
        )
    if form.added_late:  # a late variant may be longer than what the class wrote
        per_copy = max(per_copy, _longest_copy(session, form))
    outside: list[int] = sorted({r.page for r in regions if r.page > per_copy})
    if outside:
        raise ConflictError(
            code="region_page_outside",
            message=f"A copy has {per_copy} pages: no template region on page {outside[0]}",
            ids=outside,
        )
    _check_exercises(form, regions)
    names: list[TemplateRegion] = [r for r in regions if r.kind == "name"]
    _check_one_name(len(names), [r.page for r in names])


def _longest_copy(session: Session, form: ExamForm) -> int:
    """How many pages the form's longest copy has."""
    pages = (
        select(func.count(Page.id))
        .join(Submission, Submission.id == Page.submission_id)
        .where(Submission.form_id == form.id, Page.set_aside.is_(False))
        .group_by(Page.submission_id)
    )
    return max(session.scalars(pages), default=0)


def _check_one_name(names: int, pages: list[int]) -> None:
    """A form has one name box; a copy too, its own or the template's."""
    if names > 1:
        raise ConflictError(
            code="name_box_twice",
            message="A form has one name box: move it instead of drawing a second",
            ids=sorted(pages),
        )


def _check_exercises(form: ExamForm, regions: Sequence[TemplateRegion]) -> None:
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


def _apply(
    session: Session,
    stored: dict[int, Region],
    regions: Sequence[TemplateRegion],
    new_row: Callable[[], Region],
) -> dict[str, int]:
    """Regions with an id are changed (they keep it), new ones added, the stored ones not
    sent deleted. How many of each."""
    added = changed = 0
    for wanted in regions:
        row: Region | None = stored.pop(wanted.id) if wanted.id is not None else None
        if row is None:
            row = new_row()
            _assign(row, wanted)
            session.add(instance=row)
            added += 1
        elif _assign(row, wanted):
            changed += 1
    for gone in stored.values():
        session.delete(instance=gone)
    return {"added": added, "changed": changed, "deleted": len(stored)}


def _assign(row: Region, wanted: TemplateRegion) -> bool:
    """Puts the wanted values into the row; whether anything changed."""
    values: dict[str, object] = {
        "replaces_id": wanted.replaces_id if isinstance(wanted, CopyRegion) else None,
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
