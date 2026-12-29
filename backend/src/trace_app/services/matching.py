"""Matching copies to students, and students marked absent: the Students step (spec §4.4).

Names never go to the AI: the name box is cut here only for the teacher and for the name
reader on this computer (services/name_reading.py). Copies' students, variants and the
absences change only while the scans are open (between "Start scans" and grading), like the
copies themselves.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import astuple, dataclass
from pathlib import Path
from typing import Final

from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from trace_app.db.engine import end_transaction
from trace_app.db.models.absence import Absence
from trace_app.db.models.exam import Exam
from trace_app.db.models.region import Region
from trace_app.db.models.scan import Page, Submission
from trace_app.db.models.school_class import Student
from trace_app.domain.json import JSONValue
from trace_app.domain.names import student_key
from trace_app.domain.regions import Area, Rect, areas_of_copy, margin_pixels, name_boxes
from trace_app.ingestion.crops import cut, upright
from trace_app.ingestion.pdf import RENDER_DPI
from trace_app.services import answer_sheets, audit
from trace_app.services.answer_sheets import Picture
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import get_exam
from trace_app.services.graded_copies import check_graded_copies, graded_copies
from trace_app.services.released import check_copies_open
from trace_app.services.scans import check_scans_open, copies_in_strip_order
from trace_app.storage.data_dir import DataDir

NAME_MARGIN: Final[int] = margin_pixels(dpi=RENDER_DPI, mm=2)
"""Around the name box when it's shown: room for letters that cross its line."""


@dataclass(frozen=True)
class NameBox:
    """Where a copy's name is: the name box on one of its pages."""

    page: Page
    rect: Rect
    version: str
    """The same while the picture is; it changes with the box, the page or its turn."""


@dataclass(frozen=True)
class CopyMatch:
    copy: Submission
    number: int
    """Its place among the copies, from 1, as in the page strip ("Copy 3")."""
    pages: list[Page]
    """Without those set aside."""
    own_regions: int
    name: NameBox | None
    """None without a name box, or if the copy lacks the box's page."""
    graded: bool
    """It has AI grades: a new variant or setting it aside deletes them (asked first)."""


@dataclass(frozen=True)
class StudentMatch:
    student: Student
    copy_id: int | None
    absent: bool


@dataclass(frozen=True)
class Matching:
    """Everything the Students step shows."""

    exam: Exam
    copies: list[CopyMatch]
    """In the order of the page strip."""
    students: list[StudentMatch]
    """The exam's class, by name; those who left too."""
    name_box: bool
    """The name box is drawn (on any form)."""


def get_matching(session: Session, exam_id: int) -> Matching:
    exam: Exam = get_exam(session, exam_id)
    copies: list[Submission] = copies_in_strip_order(session, exam)
    regions: Sequence[Region] = session.scalars(
        select(Region).where(Region.form_id.in_([form.id for form in exam.forms]))
    ).all()
    template: dict[int | None, list[Area]] = defaultdict(list)
    own: dict[int, list[Area]] = defaultdict(list)
    for region in regions:
        if region.submission_id is None:
            template[region.form_id].append(region.area())
        else:
            own[region.submission_id].append(region.area())
    graded: set[int] = set(graded_copies(session, [copy.id for copy in copies]))
    matches: list[CopyMatch] = []
    for number, copy in enumerate(copies, start=1):
        pages: list[Page] = _pages(copy)
        areas: list[Area] = areas_of_copy(template[_form_of(exam, copy)], own[copy.id])
        matches.append(
            CopyMatch(
                copy=copy,
                number=number,
                pages=pages,
                own_regions=len(own[copy.id]),
                name=_name_box(areas, pages),
                graded=copy.id in graded,
            )
        )
    holders: dict[int, int] = {
        copy.student_id: copy.id for copy in copies if copy.student_id is not None
    }
    absent: set[int] = set(
        session.scalars(select(Absence.student_id).where(Absence.exam_id == exam.id))
    )
    students: list[Student] = sorted(
        _class_students(session, exam), key=lambda s: student_key(s.last_name, s.first_name)
    )
    return Matching(
        exam=exam,
        copies=matches,
        students=[
            StudentMatch(student=s, copy_id=holders.get(s.id), absent=s.id in absent)
            for s in students
        ],
        name_box=any(r.kind == "name" and r.submission_id is None for r in regions),
    )


def _pages(copy: Submission) -> list[Page]:
    return [page for page in copy.pages if not page.set_aside]


def _form_of(exam: Exam, copy: Submission) -> int | None:
    """The form whose regions show the copy's name: its own, or while its variant isn't
    chosen (a mixed stack) the first, since page 1 is laid out alike."""
    if copy.form_id is not None:
        return copy.form_id
    return exam.forms[0].id if exam.forms else None


def _name_box(areas: Sequence[Area], pages: Sequence[Page]) -> NameBox | None:
    boxes: list[Area] = name_boxes(areas)
    if not boxes or boxes[0].page > len(pages):
        return None
    area: Area = boxes[0]
    page: Page = pages[area.page - 1]
    inputs: list[object] = [page.id, page.rotation, astuple(area.rect), NAME_MARGIN]
    digest: str = hashlib.sha256(json.dumps(inputs).encode()).hexdigest()
    return NameBox(page=page, rect=area.rect, version=digest[:12])


def copy_name_box(session: Session, exam: Exam, copy: Submission) -> NameBox | None:
    """Where the copy's name is: its own name box, or its form's."""
    regions: Sequence[Region] = session.scalars(
        select(Region).where(
            Region.form_id == _form_of(exam, copy),
            (Region.submission_id.is_(None)) | (Region.submission_id == copy.id),
        )
    ).all()
    areas: list[Area] = areas_of_copy(
        [r.area() for r in regions if r.submission_id is None],
        [r.area() for r in regions if r.submission_id is not None],
    )
    return _name_box(areas, _pages(copy))


def _class_students(session: Session, exam: Exam) -> Sequence[Student]:
    return session.scalars(select(Student).where(Student.class_id == exam.course.class_id)).all()


def name_picture(session: Session, data_dir: DataDir, copy_id: int) -> Picture:
    """The copy's name box with a little room around it, for the teacher only (nothing is
    blacked out). 404 without a name box, or if the copy lacks its page."""
    copy: Submission = _get_copy(session, copy_id)
    name: NameBox | None = copy_name_box(session, get_exam(session, copy.exam_id), copy)
    if name is None:
        raise NotFoundError(what="name_box", id=copy.id)
    end_transaction(session)  # cutting takes a moment: others may write meanwhile
    image: Image.Image | None = cut_name_box(data_dir, name)
    if image is None:
        raise NotFoundError(what="page", id=name.page.id)
    return Picture(image=image, version=name.version)


def cut_name_box(data_dir: DataDir, name: NameBox) -> Image.Image | None:
    """The name box with `NAME_MARGIN` around it; None if the page's picture is missing."""
    path: Path = data_dir.page_image(name.page.exam_id, name.page.id)
    if not path.is_file():
        return None
    with Image.open(fp=path) as scanned:
        return cut(upright(scanned, name.page.rotation), name.rect, margin=NAME_MARGIN)


def _get_copy(session: Session, copy_id: int) -> Submission:
    copy: Submission | None = session.scalars(
        select(Submission).where(Submission.id == copy_id).options(selectinload(Submission.pages))
    ).one_or_none()
    if copy is None:
        raise NotFoundError(what="copy", id=copy_id)
    return copy


# ---- Students ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Match:
    copy_id: int
    student_id: int | None
    """None: the copy has no student any more."""


@dataclass(frozen=True)
class Moved:
    """A student taken from one copy for another: that copy is without a student now."""

    student_id: int
    from_copy: int
    to_copy: int


def match_copies(session: Session, exam_id: int, matches: Sequence[Match]) -> list[Moved]:
    """Each copy gets its student, in order; all or nothing. A student who has another copy
    of the exam moves here, and one marked absent isn't any more. Students of the exam's class
    only (those who left too). 409 `copies_released` if a copy whose report is out would change."""
    exam: Exam = get_exam(session, exam_id)
    check_scans_open(session, exam)
    copies: dict[int, Submission] = {
        copy.id: copy
        for copy in session.scalars(select(Submission).where(Submission.exam_id == exam.id))
    }
    in_class: set[int] = {s.id for s in _class_students(session, exam)}
    final: dict[int, int | None] = {copy_id: c.student_id for copy_id, c in copies.items()}
    moved: list[Moved] = []
    for match in matches:
        if match.copy_id not in copies:
            raise NotFoundError(what="copy", id=match.copy_id)
        if match.student_id is not None and match.student_id not in in_class:
            raise _not_in_class(match.student_id)
        if final[match.copy_id] == match.student_id:
            continue
        for other, student in final.items():
            if match.student_id is not None and student == match.student_id:
                final[other] = None
                moved.append(Moved(match.student_id, from_copy=other, to_copy=match.copy_id))
        final[match.copy_id] = match.student_id
    changed: list[Submission] = [c for c in copies.values() if c.student_id != final[c.id]]
    if not changed:
        return []
    check_copies_open(changed)
    changes: list[JSONValue] = [
        {"copy": c.id, "from": c.student_id, "to": final[c.id]} for c in changed
    ]
    # The database allows each student once per exam at every moment: first take the
    # students off, then give them to their copies.
    for copy in changed:
        copy.student_id = None
        copy.student_by_reader = False  # the teacher's choice now
    session.flush()
    for copy in changed:
        copy.student_id = final[copy.id]
    matched: set[int] = {s for s in final.values() if s is not None}
    session.execute(
        delete(Absence).where(Absence.exam_id == exam.id, Absence.student_id.in_(matched))
    )
    audit.record(session, entity=exam, action="copies_matched", payload={"changes": changes})
    session.commit()
    return moved


def set_absent(session: Session, exam_id: int, student_id: int, absent: bool) -> None:
    """A student of the class without a copy is marked absent, or not any more."""
    exam: Exam = get_exam(session, exam_id)
    check_scans_open(session, exam)
    student: Student | None = session.get(entity=Student, ident=student_id)
    if student is None or student.class_id != exam.course.class_id:
        raise _not_in_class(student_id)
    row: Absence | None = session.scalars(
        select(Absence).where(Absence.exam_id == exam.id, Absence.student_id == student_id)
    ).one_or_none()
    if absent == (row is not None):
        return
    if row is not None:
        session.delete(instance=row)
    else:
        has_copy: int | None = session.scalar(
            select(Submission.id).where(
                Submission.exam_id == exam.id, Submission.student_id == student_id
            )
        )
        if has_copy is not None:
            raise ConflictError(
                code="student_has_copy",
                message="This student has a copy of the exam, so they weren't absent",
                ids=[student_id],
            )
        session.add(instance=Absence(exam_id=exam.id, student_id=student_id))
    audit.record(
        session,
        entity=exam,
        action="marked_absent" if absent else "absence_cleared",
        payload={"student": student_id},
    )
    session.commit()


def _not_in_class(student_id: int) -> ConflictError:
    return ConflictError(
        code="student_not_in_class",
        message="Only students of the exam's class can be matched to its copies",
        ids=[student_id],
    )


# ---- Variants ---------------------------------------------------------------------------


def set_variant(
    session: Session, copy_id: int, form_id: int, drop_regions: bool, delete_grades: bool = False
) -> None:
    """The copy's variant. Its own regions belong to its variant: with any, 409
    `copy_has_own_regions` unless `drop_regions`, which deletes them. A graded copy: 409
    `copies_graded` unless `delete_grades` (services/graded_copies.py)."""
    copy: Submission = _get_copy(session, copy_id)
    exam: Exam = get_exam(session, copy.exam_id)
    check_scans_open(session, exam)
    if form_id not in {form.id for form in exam.forms}:
        raise NotFoundError(what="form", id=form_id)
    if copy.form_id == form_id:
        return
    own: Sequence[Region] = session.scalars(
        select(Region).where(Region.submission_id == copy.id)
    ).all()
    if own and not drop_regions:
        raise ConflictError(
            code="copy_has_own_regions",
            message=f"The copy has {len(own)} regions of its own for its variant: they'd go",
            ids=sorted(r.id for r in own),
        )
    check_graded_copies(session, exam, [copy.id], delete_grades)
    for region in own:
        session.delete(instance=region)
    before: int | None = copy.form_id
    copy.form_id = form_id
    audit.record(
        session,
        entity=exam,
        action="copy_variant_set",
        payload={"copy": copy.id, "from": before, "to": form_id, "regions_deleted": len(own)},
    )
    answer_sheets.sync(session, exam)
    session.commit()


# ---- Not a student's copy ---------------------------------------------------------------


@dataclass(frozen=True)
class SetAside:
    """What a copy set aside was, to bring it back."""

    page_ids: list[int]
    form_id: int | None
    student_id: int | None


def set_copy_aside(session: Session, copy_id: int, delete_grades: bool = False) -> SetAside:
    """Not a student's copy (a spare exam, a sample): its pages are set aside, as in the page
    strip, and the copy goes (with its answer sheets and own regions). A graded copy: 409
    `copies_graded` unless `delete_grades`."""
    copy: Submission = _get_copy(session, copy_id)
    exam: Exam = get_exam(session, copy.exam_id)
    check_scans_open(session, exam)
    check_graded_copies(session, exam, [copy.id], delete_grades)
    pages: list[Page] = list(copy.pages)
    gone = SetAside(
        page_ids=[page.id for page in pages], form_id=copy.form_id, student_id=copy.student_id
    )
    for page in pages:
        page.set_aside, page.submission = True, None
        page.upload.arranged_by_hand = True  # never split again by count
    session.flush()
    session.delete(instance=copy)
    audit.record(
        session,
        entity=exam,
        action="copy_set_aside",
        payload={"copy": copy_id, "pages": len(pages)},
    )
    answer_sheets.sync(session, exam)
    session.commit()
    return gone


def bring_back_copy(
    session: Session,
    exam_id: int,
    page_ids: Sequence[int],
    form_id: int | None,
    student_id: int | None,
) -> Submission:
    """Pages set aside become one copy again (Undo of `set_copy_aside`), with its variant and
    student if they're still free. 409 if the pages changed meanwhile."""
    exam: Exam = get_exam(session, exam_id)
    check_scans_open(session, exam)
    pages: Sequence[Page] = session.scalars(
        select(Page).where(Page.exam_id == exam.id).order_by(Page.position, Page.id)
    ).all()
    wanted: set[int] = set(page_ids)
    chosen: list[Page] = [page for page in pages if page.id in wanted]
    if not chosen or len(chosen) != len(wanted) or any(not p.set_aside for p in chosen):
        raise ConflictError(
            code="pages_not_set_aside",
            message="These pages aren't set aside any more (changed meanwhile?)",
            ids=sorted(wanted),
        )
    first, last = chosen[0].position, chosen[-1].position
    if any(first <= p.position <= last and p.submission_id is not None for p in pages):
        raise ConflictError(
            code="pages_not_together",
            message="Pages of another copy lie between these pages now",
            ids=sorted(wanted),
        )
    taken: bool = student_id is not None and (
        student_id not in {s.id for s in _class_students(session, exam)}
        or session.scalar(
            select(Submission.id).where(
                Submission.exam_id == exam.id, Submission.student_id == student_id
            )
        )
        is not None
    )
    copy = Submission(
        exam_id=exam.id,
        form_id=form_id if form_id in {form.id for form in exam.forms} else None,
        student_id=None if taken else student_id,
    )
    session.add(instance=copy)
    for page in chosen:
        page.set_aside, page.submission = False, copy
    session.flush()
    if copy.student_id is not None:
        session.execute(
            delete(Absence).where(Absence.exam_id == exam.id, Absence.student_id == student_id)
        )
    audit.record(
        session,
        entity=exam,
        action="copy_brought_back",
        payload={"copy": copy.id, "pages": len(chosen)},
    )
    answer_sheets.sync(session, exam)
    session.commit()
    return copy


def absent_students(session: Session, exam_id: int) -> list[Student]:
    """Marked absent, by name."""
    return list(
        session.scalars(
            select(Student)
            .join(Absence, Absence.student_id == Student.id)
            .where(Absence.exam_id == exam_id)
            .order_by(Student.last_name, Student.first_name)
        )
    )
