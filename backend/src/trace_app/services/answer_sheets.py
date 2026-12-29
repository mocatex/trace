"""Answer sheets: one per copy and exercise, each with its own pseudonym (spec §4.4).

A copy gets its answer sheets as soon as it exists and its variant is known: `sync` runs
wherever copies come into being (a rendered upload, a new split, a cut in the page strip).
A copy that goes (joined, its upload deleted) takes its answer sheets along: nothing refers
to them before grading. An image answer is cut from the copy's pages whenever it's shown or
sent (ingestion/crops.py): exactly what the AI gets.

The outlier check (`check_exercise`) shows one exercise's answer of every copy, with what
is sure to be wrong: a page the copy lacks, an extra page no answer covers.

Whether an answer is blank is measured by services/blanks.py: whoever shows or uses it calls
`blanks.measure` on the answers first.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import astuple, dataclass
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from trace_app.db.engine import end_transaction
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam, ExamForm, Exercise
from trace_app.db.models.region import Region
from trace_app.db.models.scan import Page, Submission
from trace_app.domain.pseudonyms import new_pseudonyms
from trace_app.domain.regions import (
    HIDDEN,
    Area,
    Box,
    Rect,
    answer_areas,
    areas_of_copy,
    masks_on,
    pixel_box,
    shown_size,
    uncovered_pages,
)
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
    page: Page | None
    """The copy's page it's cut from; None if the copy has no such page (an extra sheet
    missing, a copy cut short): the part can't be cut."""
    masks: tuple[Rect, ...]
    """The masks on its page: blacked out."""
    version: str | None
    """Changes whenever the picture would (its page, the page's rotation, the region, the
    masks on the page), so a browser never shows an outdated one. None if it can't be cut."""
    frame: Rect | None = None
    """Where the region lies inside the picture (fractions of it): the rest is the margin.
    None if it can't be cut, or the page's size isn't known."""


@dataclass(frozen=True)
class Answer:
    """An answer sheet with the parts its answer is cut into, in reading order (none while
    its exercise has no region)."""

    sheet: AnswerSheet
    parts: list[Part]
    released: bool = False
    """The copy's report is out: the answer and its result stay as they are."""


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
    return [
        _answer(sheet, areas, copy)
        for sheet in sorted(sheets, key=lambda s: order.get(s.exercise_id, len(order)))
    ]


def answers_of_exam(session: Session, exam: Exam) -> list[Answer]:
    """Every answer sheet of the exam with its parts, by copy and in the form's order."""
    copies: Sequence[Submission] = session.scalars(
        select(Submission)
        .where(Submission.exam_id == exam.id, Submission.form_id.is_not(None))
        .options(selectinload(Submission.pages))
        .order_by(Submission.id)
    ).all()
    template: defaultdict[int, list[Area]] = defaultdict(list)
    own: defaultdict[int, list[Area]] = defaultdict(list)
    for region in session.scalars(
        select(Region).where(Region.form_id.in_({copy.form_id for copy in copies}))
    ):
        if region.submission_id is None:
            template[region.form_id].append(region.area())
        else:
            own[region.submission_id].append(region.area())
    sheets: defaultdict[int, list[AnswerSheet]] = defaultdict(list)
    for sheet in session.scalars(
        select(AnswerSheet).where(AnswerSheet.submission_id.in_([c.id for c in copies]))
    ):
        sheets[sheet.submission_id].append(sheet)
    order: dict[int, int] = {
        exercise.id: exercise.position for form in exam.forms for exercise in form.exercises
    }
    answers: list[Answer] = []
    for copy in copies:
        areas: list[Area] = areas_of_copy(template[copy.form_id or 0], own[copy.id])
        answers.extend(
            _answer(sheet, areas, copy)
            for sheet in sorted(sheets[copy.id], key=lambda s: order.get(s.exercise_id, 0))
        )
    return answers


def answer_of(session: Session, sheet_id: int) -> Answer:
    """One answer sheet with its parts. 404 if there's no such sheet."""
    sheet: AnswerSheet | None = session.get(entity=AnswerSheet, ident=sheet_id)
    if sheet is None:
        raise NotFoundError(what="answer_sheet", id=sheet_id)
    copy: Submission = session.scalars(
        select(Submission)
        .where(Submission.id == sheet.submission_id)
        .options(selectinload(Submission.pages))
    ).one()
    return _answer(sheet, _areas(session, copy), copy)


def _answer(sheet: AnswerSheet, areas: Sequence[Area], copy: Submission) -> Answer:
    """`areas`: the regions that apply to the copy."""
    pages: list[Page] = [page for page in copy.pages if not page.set_aside]
    return Answer(
        sheet=sheet,
        parts=[_part(area, areas, pages) for area in answer_areas(areas, sheet.exercise_id)],
        released=copy.released,
    )


def _part(area: Area, areas: Sequence[Area], pages: Sequence[Page]) -> Part:
    masks: tuple[Rect, ...] = tuple(masks_on(areas, area.page))
    if area.page > len(pages):
        return Part(area=area, page=None, masks=masks, version=None)
    page: Page = pages[area.page - 1]
    inputs: list[object] = [
        page.id,
        page.rotation,
        astuple(area.rect),
        sorted(astuple(mask) for mask in masks),
        MARGIN,
    ]
    digest: str = hashlib.sha256(json.dumps(inputs).encode()).hexdigest()
    return Part(
        area=area, page=page, masks=masks, version=digest[:12], frame=_frame(area.rect, page)
    )


def _frame(rect: Rect, page: Page) -> Rect | None:
    """The region inside its picture, which is the region grown by the margin and kept on
    the page (as `cut` does)."""
    if page.width is None or page.height is None:
        return None
    width, height = shown_size(page.width, page.height, page.rotation)
    outer: Box = pixel_box(rect, width, height, MARGIN)
    inner: Box = pixel_box(rect, width, height)
    return Rect(
        x=(inner.left - outer.left) / outer.width,
        y=(inner.top - outer.top) / outer.height,
        width=inner.width / outer.width,
        height=inner.height / outer.height,
    )


@dataclass(frozen=True)
class Picture:
    image: Image.Image
    version: str
    """As in `Part`: the same while the picture is."""


def answer_picture(session: Session, data_dir: DataDir, sheet_id: int, part: int) -> Picture:
    """Part `part` (from 1) of an image answer, exactly as the AI gets it: cut from the page
    turned upright, with the margin, the page's masks blacked out. 404 if there's no such
    part, or its page isn't there (a copy with fewer pages than the region's, or a picture
    deleted by hand)."""
    parts: list[Part] = answer_of(session, sheet_id).parts
    if not 1 <= part <= len(parts):
        raise NotFoundError(what="answer_part", id=part)
    found: Part = parts[part - 1]
    if found.page is None or found.version is None:
        raise NotFoundError(what="answer_part", id=part)
    end_transaction(session)  # cutting takes a moment: others may write meanwhile
    image: Image.Image | None = cut_part(data_dir, found)
    if image is None:
        raise NotFoundError(what="page", id=found.page.id)
    return Picture(image=image, version=found.version)


def cut_part(data_dir: DataDir, part: Part) -> Image.Image | None:
    """The part's picture as the AI gets it; None if its page is missing, or its picture
    (deleted by hand)."""
    if part.page is None:
        return None
    page: Page = part.page
    path: Path = data_dir.page_image(page.exam_id, page.id)
    if not path.is_file():
        return None
    with Image.open(fp=path) as scanned:
        return cut(upright(scanned, page.rotation), part.area.rect, part.masks)


# ---- The outlier check ----


@dataclass(frozen=True)
class CopyCheck:
    """One copy's answer to the checked exercise."""

    copy_id: int
    answer: Answer
    own_regions: bool
    """The copy has its own regions for this answer (or masks on its pages)."""
    page_missing: bool
    """A region is on a page the copy doesn't have: that part can't be cut."""


@dataclass(frozen=True)
class ExerciseCheck:
    copies: list[CopyCheck]
    """The copies of the exercise's form, by id."""
    extra_pages: dict[int, list[int]]
    """Copy id → its pages after the printed ones that no answer region covers."""


def check_exercise(session: Session, data_dir: DataDir, exercise_id: int) -> ExerciseCheck:
    """Every copy's answer to one exercise, with what may be wrong with it."""
    exercise: Exercise | None = session.get(entity=Exercise, ident=exercise_id)
    if exercise is None:
        raise NotFoundError(what="exercise", id=exercise_id)
    form: ExamForm = session.get_one(entity=ExamForm, ident=exercise.form_id)
    exam: Exam = session.get_one(entity=Exam, ident=form.exam_id)
    copies: Sequence[Submission] = session.scalars(
        select(Submission)
        .where(Submission.form_id == form.id)
        .options(selectinload(Submission.pages))
        .order_by(Submission.id)
    ).all()
    regions: Sequence[Region] = session.scalars(
        select(Region).where(Region.form_id == form.id)
    ).all()
    template: list[Area] = [r.area() for r in regions if r.submission_id is None]
    own: defaultdict[int, list[Area]] = defaultdict(list)
    for region in regions:
        if region.submission_id is not None:
            own[region.submission_id].append(region.area())
    sheets: dict[int, AnswerSheet] = {
        sheet.submission_id: sheet
        for sheet in session.scalars(
            select(AnswerSheet).where(AnswerSheet.exercise_id == exercise.id)
        )
    }

    checks: list[CopyCheck] = []
    extra_pages: dict[int, list[int]] = {}
    for copy in copies:
        areas: list[Area] = areas_of_copy(template, own[copy.id])
        pages: int = sum(not page.set_aside for page in copy.pages)
        uncovered: list[int] = uncovered_pages(areas, pages, exam.pages_per_copy)
        if uncovered:
            extra_pages[copy.id] = uncovered
        sheet: AnswerSheet | None = sheets.get(copy.id)
        if sheet is None:
            continue  # created by `sync` with the copy; none only for a moment
        answer: Answer = _answer(sheet, areas, copy)
        answer_pages: set[int] = {part.area.page for part in answer.parts}
        checks.append(
            CopyCheck(
                copy_id=copy.id,
                answer=answer,
                own_regions=any(
                    a.exercise_id == exercise.id or (a.kind in HIDDEN and a.page in answer_pages)
                    for a in own[copy.id]
                ),
                page_missing=any(part.version is None for part in answer.parts),
            )
        )
    return ExerciseCheck(copies=checks, extra_pages=extra_pages)


@dataclass(frozen=True)
class CutProblems:
    """What can't reach the AI as drawn, on one copy."""

    copy_id: int
    form_id: int
    missing: list[tuple[int, int]]
    """(Exercise id, page): an answer region on a page the copy doesn't have."""
    extra_pages: list[int]
    """Its pages after the printed ones that no answer region covers."""


def cut_problems(session: Session, exam: Exam) -> list[CutProblems]:
    """The copies (of a known variant) with an answer region on a page they lack, or with an
    extra page no answer region covers, by id. Reads only the regions and page counts."""
    copies: Sequence[Submission] = session.scalars(
        select(Submission)
        .where(Submission.exam_id == exam.id, Submission.form_id.is_not(None))
        .options(selectinload(Submission.pages))
        .order_by(Submission.id)
    ).all()
    template: defaultdict[int, list[Area]] = defaultdict(list)
    own: defaultdict[int, list[Area]] = defaultdict(list)
    for region in session.scalars(
        select(Region).where(Region.form_id.in_({copy.form_id for copy in copies}))
    ):
        if region.submission_id is None:
            template[region.form_id].append(region.area())
        else:
            own[region.submission_id].append(region.area())
    found: list[CutProblems] = []
    for copy in copies:
        form_id: int = copy.form_id or 0  # only copies of a known variant are loaded
        areas: list[Area] = areas_of_copy(template[form_id], own[copy.id])
        pages: int = sum(not page.set_aside for page in copy.pages)
        missing: list[tuple[int, int]] = sorted(
            {
                (area.exercise_id, area.page)
                for area in areas
                if area.kind == "answer" and area.exercise_id is not None and area.page > pages
            }
        )
        extra: list[int] = uncovered_pages(areas, pages, exam.pages_per_copy)
        if missing or extra:
            found.append(
                CutProblems(copy_id=copy.id, form_id=form_id, missing=missing, extra_pages=extra)
            )
    return found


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
