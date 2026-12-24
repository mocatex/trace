"""Answer sheets: one per copy and exercise, each with its own pseudonym (spec §4.4).

A copy gets its answer sheets as soon as it exists and its variant is known: `sync` runs
wherever copies come into being (a rendered upload, a new split, a cut in the page strip).
A copy that goes (joined, its upload deleted) takes its answer sheets along: nothing refers
to them before grading. An image answer is cut from the copy's pages whenever it's shown or
sent (ingestion/crops.py): exactly what the AI gets.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import astuple, dataclass

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam, ExamForm
from trace_app.db.models.region import Region
from trace_app.db.models.scan import Page, Submission
from trace_app.domain.pseudonyms import new_pseudonyms
from trace_app.domain.regions import Area, answer_areas, areas_of_copy, masks_on
from trace_app.ingestion.crops import MARGIN, cut, upright
from trace_app.services import audit
from trace_app.services.errors import NotFoundError
from trace_app.storage.data_dir import DataDir


def sync(session: Session, exam: Exam) -> None:
    """Every copy whose variant is known gets an answer sheet for each exercise of its form;
    answer sheets of another form go (a copy whose variant changed). Called before the
    caller's commit."""
    session.flush()  # new copies get their ids, deleted ones are gone
    copies: Sequence[Submission] = session.scalars(
        select(Submission).where(Submission.exam_id == exam.id)
    ).all()
    exercises: dict[int, list[int]] = {
        form.id: [exercise.id for exercise in form.exercises] for form in exam.forms
    }
    sheets: Sequence[AnswerSheet] = session.scalars(
        select(AnswerSheet).join(Submission).where(Submission.exam_id == exam.id)
    ).all()
    have: set[tuple[int, int]] = {(s.submission_id, s.exercise_id) for s in sheets}
    wanted: set[tuple[int, int]] = {
        (copy.id, exercise_id)
        for copy in copies
        if copy.form_id is not None
        for exercise_id in exercises.get(copy.form_id, [])
    }
    removed: list[AnswerSheet] = [
        s for s in sheets if (s.submission_id, s.exercise_id) not in wanted
    ]
    for sheet in removed:
        session.delete(sheet)
    missing: list[tuple[int, int]] = sorted(wanted - have)
    if not missing and not removed:
        return
    taken: set[str] = set(session.scalars(select(AnswerSheet.pseudonym)))
    for (copy_id, exercise_id), pseudonym in zip(
        missing, new_pseudonyms(len(missing), taken), strict=True
    ):
        session.add(
            AnswerSheet(submission_id=copy_id, exercise_id=exercise_id, pseudonym=pseudonym)
        )
    audit.record(
        session,
        entity=exam,
        action="answer_sheets_updated",
        payload={"added": len(missing), "removed": len(removed)},
    )


@dataclass(frozen=True)
class Part:
    """One picture of an answer: one region."""

    area: Area
    version: str | None
    """Changes whenever the picture would (its page, the page's rotation, the region, the
    masks on the page), so a browser never shows an outdated one. None if the copy has no
    such page (an extra sheet missing, a copy cut short): the part can't be cut."""


@dataclass(frozen=True)
class Answer:
    """An answer sheet with the parts its answer is cut into, in reading order (none while
    its exercise has no region)."""

    sheet: AnswerSheet
    parts: list[Part]


def answers_of_copy(session: Session, copy_id: int) -> list[Answer]:
    """A copy's answer sheets, in the order of its form's exercises; none while its variant
    isn't known."""
    copy: Submission | None = session.scalars(
        select(Submission).where(Submission.id == copy_id).options(selectinload(Submission.pages))
    ).one_or_none()
    if copy is None:
        raise NotFoundError(what="copy", id=copy_id)
    if copy.form_id is None:
        return []
    form: ExamForm = session.get_one(entity=ExamForm, ident=copy.form_id)
    order: dict[int, int] = {exercise.id: i for i, exercise in enumerate(form.exercises)}
    sheets: Sequence[AnswerSheet] = session.scalars(
        select(AnswerSheet).where(AnswerSheet.submission_id == copy.id)
    ).all()
    areas: list[Area] = _areas(session, copy)
    pages: list[Page] = [page for page in copy.pages if not page.set_aside]
    return [
        Answer(
            sheet=sheet,
            parts=[_part(area, areas, pages) for area in answer_areas(areas, sheet.exercise_id)],
        )
        for sheet in sorted(sheets, key=lambda s: order.get(s.exercise_id, len(order)))
    ]


def _part(area: Area, areas: Sequence[Area], pages: Sequence[Page]) -> Part:
    if area.page > len(pages):
        return Part(area=area, version=None)
    page: Page = pages[area.page - 1]
    inputs: list[object] = [
        page.id,
        page.rotation,
        astuple(area.rect),
        sorted(astuple(mask) for mask in masks_on(areas, area.page)),
        MARGIN,
    ]
    digest: str = hashlib.sha256(json.dumps(inputs).encode()).hexdigest()
    return Part(area=area, version=digest[:12])


def answer_picture(session: Session, data_dir: DataDir, sheet_id: int, part: int) -> Image.Image:
    """Part `part` (from 1) of an image answer, exactly as the AI gets it: cut from the page
    turned upright, with the margin, the page's masks blacked out. 404 if there's no such
    part, or its page isn't there (a copy with fewer pages than the region's)."""
    sheet: AnswerSheet | None = session.get(entity=AnswerSheet, ident=sheet_id)
    if sheet is None:
        raise NotFoundError(what="answer_sheet", id=sheet_id)
    copy: Submission = session.scalars(
        select(Submission)
        .where(Submission.id == sheet.submission_id)
        .options(selectinload(Submission.pages))
    ).one()
    areas: list[Area] = _areas(session, copy)
    parts: list[Area] = answer_areas(areas, sheet.exercise_id)
    pages: list[Page] = [page for page in copy.pages if not page.set_aside]
    if not 1 <= part <= len(parts) or parts[part - 1].page > len(pages):
        raise NotFoundError(what="answer_part", id=part)
    area: Area = parts[part - 1]
    page: Page = pages[area.page - 1]
    with Image.open(fp=data_dir.page_image(page.exam_id, page.id)) as scanned:
        return cut(upright(scanned, page.rotation), area.rect, masks=masks_on(areas, area.page))


def _areas(session: Session, copy: Submission) -> list[Area]:
    """The regions that apply to the copy: its form's template and its own."""
    regions: Sequence[Region] = session.scalars(
        select(Region).where(
            Region.form_id == copy.form_id,
            (Region.submission_id.is_(None)) | (Region.submission_id == copy.id),
        )
    ).all()
    template: list[Area] = [r.area() for r in regions if r.submission_id is None]
    own: list[Area] = [r.area() for r in regions if r.submission_id is not None]
    return areas_of_copy(template, own)
