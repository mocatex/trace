"""Scans of an exam: uploading PDFs, rendering their pages (in a job), splitting them into
copies, and the checks shown with them (spec §4.2, manual path).

After an upload a job renders every page (`render_page`, one page per item), then `arrange`
sets empty pages aside, splits each class stack into copies (at every page 1, or by the page
count when page 1 can't be told apart) and turns pages that lie upside down. The teacher
checks the result in the page strip.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from io import SEEK_END
from pathlib import Path
from typing import BinaryIO, Literal

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.orm import Session, joinedload, selectinload, sessionmaker

from trace_app.db.base import WITH_TRASH
from trace_app.db.models.exam import Exam, ExamForm
from trace_app.db.models.region import Region
from trace_app.db.models.scan import Page, Submission, Upload
from trace_app.db.models.school_class import Student
from trace_app.db.models.trash import TrashEntry
from trace_app.db.queries import rows_changed
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.scans import (
    MAX_FILE_BYTES,
    MAX_PAGES,
    MAX_PAGES_PER_COPY,
    CopyPages,
    ScanWarning,
    UploadStatus,
    warnings,
)
from trace_app.domain.strip import Strip, StripError, changed_pages, check_strip, copies_of
from trace_app.ingestion import arrange, page_images, pdf
from trace_app.ingestion.arrange import Signature
from trace_app.services import answer_sheets, audit
from trace_app.services.batch import get_all
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import check_before_grading, get_exam
from trace_app.services.graded_copies import check_graded_copies, graded_copies
from trace_app.services.jobs import create_job
from trace_app.services.released import check_copies_open, check_exam_open
from trace_app.storage import scan_files, trash_files
from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import FileTooLargeError, copy_atomic, write_atomic

RENDER_JOB = "render_scans"
"""The job type that renders uploads (jobs/render_scans.py)."""

type UploadKind = Literal["stack", "per_student"]


@dataclass(frozen=True)
class ScanFile:
    """An uploaded file as it arrives: its name and its content (seekable)."""

    name: str
    content: BinaryIO


@dataclass(frozen=True)
class Scans:
    """Everything the Scans step shows."""

    exam: Exam
    students: int
    """Active students of the class."""
    uploads: list[Upload]
    copies: list[Submission]
    """In the order of their first page."""
    graded: set[int]
    """The copies with AI grades (after going back to the scans): changing them asks first."""
    pages: list[Page]
    """In the order of the page strip."""
    warnings: list[ScanWarning]


def get_scans(session: Session, exam_id: int) -> Scans:
    exam: Exam = get_exam(session, exam_id)
    pages: list[Page] = list(
        session.scalars(
            statement=select(Page).where(Page.exam_id == exam.id).order_by(Page.position, Page.id)
        )
    )
    copies: list[Submission] = copies_in_strip_order(session, exam)
    students: int = _active_students(session, exam)
    return Scans(
        exam=exam,
        students=students,
        uploads=list(
            session.scalars(
                statement=select(Upload)
                .where(Upload.exam_id == exam.id)
                .order_by(Upload.id)
                .options(selectinload(Upload.job))  # for each upload's status, in one query
            )
        ),
        copies=copies,
        graded=set(graded_copies(session, [copy.id for copy in copies])),
        pages=pages,
        warnings=warnings(
            copies=[
                CopyPages(id=copy.id, pages=sum(not page.set_aside for page in copy.pages))
                for copy in copies
            ],
            pages_per_copy=exam.pages_per_copy,
            students=students,
        ),
    )


def copies_in_strip_order(session: Session, exam: Exam) -> list[Submission]:
    """The exam's copies with their pages, in the order of their first page: "Copy 1", 2, …"""
    copies: list[Submission] = list(
        session.scalars(
            statement=select(Submission)
            .where(Submission.exam_id == exam.id)
            .options(selectinload(Submission.pages))
            # Loaded copies keep their pages in the order they were loaded in (sessions don't
            # expire on commit): after the strip was arranged, read them again.
            .execution_options(populate_existing=True)
        )
    )
    first: dict[int, int] = {
        copy.id: min((page.position for page in copy.pages), default=0) for copy in copies
    }
    copies.sort(key=lambda copy: (first[copy.id], copy.id))
    return copies


# ---- Uploading --------------------------------------------------------------------------


def upload_scans(
    session: Session,
    data_dir: DataDir,
    exam_id: int,
    files: Sequence[ScanFile],
    kind: UploadKind,
    form_id: int | None,
    pages_per_copy: int | None,
    drop_regions: bool = False,
) -> list[Upload]:
    """Store the PDFs (each its own upload) and start one job that renders them. All files or
    none. `form_id`: their variant; None for a mixed stack (or the only form of a class exam).
    `pages_per_copy`: required at the exam's first upload; `drop_regions` as in
    `set_pages_per_copy`."""
    exam: Exam = get_exam(session, exam_id)
    check_scans_open(session, exam)
    if not files:
        raise ConflictError(code="upload_no_files", message="Choose at least one PDF")
    form: ExamForm | None = _upload_form(exam, form_id)
    if pages_per_copy is not None:
        _set_pages_per_copy(session, exam, pages_per_copy, drop_regions, delete_grades=False)
    elif exam.pages_per_copy is None:
        raise ConflictError(
            code="pages_per_copy_missing",
            message="Say how many pages one copy has before the first upload",
            ids=[exam.id],
        )
    job = create_job(session, type=RENDER_JOB, payload={}, exam_id=exam.id)
    position: int = _next_position(session, exam)
    uploads: list[Upload] = []
    stored: list[Path] = []
    try:
        for file in files:
            upload: Upload = _store(session, data_dir, exam, file, kind, form, position)
            upload.job = job
            stored.append(_file_of(data_dir, upload))
            uploads.append(upload)
            position += upload.page_count
        for upload in uploads:
            audit.record(
                session,
                entity=upload,
                action="created",
                payload={
                    "kind": kind,
                    "form": form.label if form else None,
                    "pages": upload.page_count,
                },
            )
        session.commit()
    except BaseException:
        session.rollback()
        for path in stored:
            scan_files.remove_scan(path)
        raise
    return uploads


def _store(
    session: Session,
    data_dir: DataDir,
    exam: Exam,
    file: ScanFile,
    kind: UploadKind,
    form: ExamForm | None,
    position: int,
) -> Upload:
    """Check the file, add its upload and pages, and save it under its own name."""
    name: str = Path(file.name).name.strip()[:200] or "scan.pdf"
    file.content.seek(0, SEEK_END)
    if file.content.tell() > MAX_FILE_BYTES:
        raise _rejected(code="scan_too_large", name=name, reason="larger than 500 MB")
    file.content.seek(0)
    try:
        count: int = pdf.count_pages(file.content)
    except pdf.PdfUnreadableError as error:
        raise _rejected(code="scan_unreadable", name=name, reason=str(error)) from error
    if count == 0 or count > MAX_PAGES:
        raise _rejected(
            code="scan_page_count", name=name, reason=f"{count} pages (1-{MAX_PAGES} allowed)"
        )
    upload = Upload(
        exam_id=exam.id,
        form_id=form.id if form else None,
        kind=kind,
        original_name=name,
        page_count=count,
    )
    session.add(instance=upload)
    session.flush()  # from here on no other upload can take the same name
    upload.file_name = _free_name(session, data_dir, exam, name)
    session.flush()
    file.content.seek(0)
    try:
        copy_atomic(_file_of(data_dir, upload), file.content, MAX_FILE_BYTES)
    except FileTooLargeError as error:
        raise _rejected(code="scan_too_large", name=name, reason=str(error)) from error
    session.add_all(
        instances=[
            Page(exam_id=exam.id, upload=upload, source_index=index, position=position + index)
            for index in range(count)
        ]
    )
    return upload


def _file_of(data_dir: DataDir, upload: Upload) -> Path:
    assert upload.file_name is not None  # every upload has one after TRACE's start
    return data_dir.scan_file(upload.exam.exam_code, upload.file_name)


def _free_name(session: Session, data_dir: DataDir, exam: Exam, name: str) -> str:
    """Not one of another upload, nor of a file the teacher put into the folder."""
    on_disk: set[str] = scan_files.names_in(data_dir.scans_of(exam.exam_code))
    return scan_files.free_name(name, taken=on_disk | _names_of(session, exam.id))


def _names_of(session: Session, exam_id: int) -> set[str]:
    names = session.scalars(select(Upload.file_name).where(Upload.exam_id == exam_id))
    return {name for name in names if name is not None}


def name_stored_scans(session: Session, data_dir: DataDir) -> None:
    """At startup, once for uploads from before M15: scans/<exam id>/<upload id>.pdf becomes
    scans/<exam code>/<its own name>.pdf, in the trash too. If TRACE stops in between, the next
    start picks the same names and goes on."""
    uploads: Sequence[Upload] = session.scalars(
        select(Upload)
        .where(Upload.file_name.is_(None))
        .options(joinedload(Upload.exam))
        .order_by(Upload.id),
        execution_options=WITH_TRASH,
    ).all()
    for upload in uploads:
        exam: Exam = upload.exam
        name: str = scan_files.free_name(upload.original_name, _names_of(session, exam.id))
        folders: list[tuple[Path, Path]] = [
            (data_dir.scans / str(exam.id), data_dir.scans_of(exam.exam_code))
        ]
        if exam.trash_id is not None:
            entry: TrashEntry = session.get_one(TrashEntry, exam.trash_id)
            trashed: Path = trash_files.scans_in_trash(data_dir, entry.folder, exam.exam_code)
            folders.append((trashed, trashed))
        for old, new in folders:
            path: Path = old / f"{upload.id}.pdf"
            if path.is_file():
                new.mkdir(parents=True, exist_ok=True)
                path.rename(new / name)
        upload.file_name = name
        session.commit()


def _rejected(code: str, name: str, reason: str) -> ConflictError:
    return ConflictError(code=code, message=f"{name}: {reason}")


def _upload_form(exam: Exam, form_id: int | None) -> ExamForm | None:
    if form_id is None:
        return exam.forms[0] if exam.mode == "class" else None
    for form in exam.forms:
        if form.id == form_id:
            return form
    raise NotFoundError(what="form", id=form_id)


def _next_position(session: Session, exam: Exam) -> int:
    last: int | None = session.scalar(
        statement=select(func.max(Page.position)).where(Page.exam_id == exam.id)
    )
    return 0 if last is None else last + 1


# ---- Rendering (job items) --------------------------------------------------------------


def rendering_plan(session: Session, job_id: int) -> tuple[int, list[int]]:
    """The pages of the job's uploads: (how many, the ids of those not rendered yet)."""
    rows: Sequence[tuple[int, int | None]] = session.execute(
        statement=select(Page.id, Page.width)
        .join(Upload, Upload.id == Page.upload_id)
        .where(Upload.job_id == job_id)
        .order_by(Page.position)
    ).all()
    return len(rows), [page_id for page_id, width in rows if width is None]


def render_page(session_factory: sessionmaker[Session], data_dir: DataDir, page_id: int) -> None:
    """Render one page and store its image and thumbnail. Nothing happens if it's rendered
    already or its upload was deleted, so it can run again after a stop."""
    with session_factory() as session:
        page: Page | None = session.get(entity=Page, ident=page_id)
        if page is None or page.rendered:
            return
        exam_id, index = page.exam_id, page.source_index
        path: Path = _file_of(data_dir, page.upload)
    # No database session while rendering: it takes a moment, and others may write meanwhile.
    rendered = page_images.prepare(pdf.render_page(path, index))
    write_atomic(data_dir.page_image(exam_id, page_id), rendered.image)
    write_atomic(data_dir.page_thumbnail(exam_id, page_id), rendered.thumbnail)
    with session_factory() as session:
        session.execute(
            statement=update(Page)
            .where(Page.id == page_id)
            .values(width=rendered.width, height=rendered.height, empty=rendered.empty)
        )
        session.commit()


# ---- Splitting into copies (after the last page) ----------------------------------------


def split_into_copies(session: Session, data_dir: DataDir, job_id: int) -> None:
    """Make copies of the job's rendered uploads: empty pages set aside, stacks split, pages
    that lie upside down turned. Done once per upload (they get their `split_method`)."""
    uploads: list[Upload] = list(
        session.scalars(
            statement=select(Upload)
            .where(Upload.job_id == job_id, Upload.split_method.is_(None))
            .order_by(Upload.id)
        )
    )
    if not uploads:
        return
    exam: Exam = uploads[0].exam
    signature: Callable[[Page], Signature] = _signatures(data_dir)
    old_copies: list[list[Page]] = _copies_of(session, exam)
    new_copies: list[list[Page]] = []
    for upload in uploads:
        live: list[Page] = []
        for page in upload.pages:
            page.set_aside = page.empty
            if not page.empty:
                live.append(page)
        groups, upload.split_method = _split(upload, live, exam.pages_per_copy, signature)
        for group in groups:
            copy = Submission(exam_id=exam.id, form_id=upload.form_id)
            session.add(instance=copy)
            for page in group:
                page.submission = copy
        new_copies.extend(groups)
    _turn_upside_down(new_copies, old_copies, signature)
    for upload in uploads:
        audit.record(
            session,
            entity=upload,
            action="split",
            payload={
                "method": upload.split_method,
                "copies": len({page.submission for page in upload.pages if page.submission}),
                "set_aside": sum(page.set_aside for page in upload.pages),
                "turned": sum(page.auto_rotated for page in upload.pages),
            },
        )
    answer_sheets.sync(session, exam)
    session.commit()


def _split(
    upload: Upload,
    live: list[Page],
    pages_per_copy: int | None,
    signature: Callable[[Page], Signature],
) -> tuple[list[list[Page]], str]:
    """The copies of an upload's pages (without empty ones), and how they were found."""
    if upload.kind == "per_student":
        return ([live] if live else []), "file"
    firsts: list[bool] | None = arrange.find_first_pages([signature(page) for page in live])
    if firsts is not None:
        return [[live[i] for i in copy] for copy in arrange.split_at(firsts)], "first_pages"
    per_copy: int = pages_per_copy or max(len(live), 1)
    groups: list[list[int]] = arrange.split_by_count(count=len(live), per_copy=per_copy)
    return [[live[i] for i in copy] for copy in groups], "page_count"


def _turn_upside_down(
    new_copies: list[list[Page]],
    old_copies: list[list[Page]],
    signature: Callable[[Page], Signature],
) -> None:
    """Compare the new copies' pages place by place (all pages 1, all pages 2, …) with each
    other and with the copies already there; turn the ones that lie upside down."""
    places: int = max((len(copy) for copy in new_copies), default=0)
    for place in range(places):
        undecided: list[Page] = [copy[place] for copy in new_copies if len(copy) > place]
        reference: list[Signature] = [
            arrange.turned(signature(page)) if page.rotation == 180 else signature(page)
            for copy in old_copies
            if len(copy) > place and (page := copy[place]).rotation in {0, 180}
        ]
        turn: list[bool] = arrange.pages_to_turn(
            undecided=[signature(page) for page in undecided], reference=reference
        )
        for page, upside_down in zip(undecided, turn, strict=True):
            if upside_down:
                page.rotation = 180
                page.auto_rotated = True


def _copies_of(session: Session, exam: Exam) -> list[list[Page]]:
    """The exam's copies as they are: their pages in order, without those set aside."""
    copies: Sequence[Submission] = session.scalars(
        statement=select(Submission)
        .where(Submission.exam_id == exam.id)
        .options(selectinload(Submission.pages))
    ).all()
    return [[page for page in copy.pages if not page.set_aside] for copy in copies]


def _signatures(data_dir: DataDir) -> Callable[[Page], Signature]:
    """Signatures from the pages' thumbnails, each read once."""
    known: dict[int, Signature] = {}

    def signature(page: Page) -> Signature:
        if page.id not in known:
            path: Path = data_dir.page_thumbnail(page.exam_id, page.id)
            known[page.id] = (
                page_images.signature(path.read_bytes())
                if path.is_file()
                else page_images.blank_signature()
            )
        return known[page.id]

    return signature


# ---- Pages per copy ---------------------------------------------------------------------


def set_pages_per_copy(
    session: Session,
    exam_id: int,
    pages_per_copy: int,
    drop_regions: bool = False,
    delete_grades: bool = False,
) -> None:
    """Change how many pages a copy has; stacks that were split by the page count are split
    again, unless the teacher changed their copies by hand.

    Template regions on the pages after the new count would show on no page: 409
    `pages_per_copy_regions` (their ids) unless `drop_regions`, which deletes them (and the
    copies' replacements of them). Graded copies split again: 409 `copies_graded` unless
    `delete_grades`."""
    exam: Exam = get_exam(session, exam_id)
    check_scans_open(session, exam)
    _set_pages_per_copy(session, exam, pages_per_copy, drop_regions, delete_grades)
    session.commit()


def _set_pages_per_copy(
    session: Session, exam: Exam, pages_per_copy: int, drop_regions: bool, delete_grades: bool
) -> None:
    if not 1 <= pages_per_copy <= MAX_PAGES_PER_COPY:
        raise ConflictError(
            code="pages_per_copy_invalid",
            message=f"A copy has 1 to {MAX_PAGES_PER_COPY} pages",
            ids=[exam.id],
        )
    if exam.pages_per_copy == pages_per_copy:
        return
    check_exam_open(exam)  # 409 exam_released: it decides what the released copies' pages are
    beyond: list[Region] = list(
        session.scalars(
            statement=select(Region)
            .where(
                Region.form_id.in_([form.id for form in exam.forms]),
                Region.submission_id.is_(None),
                Region.page > pages_per_copy,
            )
            .order_by(Region.id)
        )
    )
    if beyond and not drop_regions:
        raise ConflictError(
            code="pages_per_copy_regions",
            message=f"{len(beyond)} regions lie after page {pages_per_copy}: they'd be deleted",
            ids=[region.id for region in beyond],
        )
    split_again: list[Upload] = list(
        session.scalars(
            statement=select(Upload).where(
                Upload.exam_id == exam.id,
                Upload.split_method == "page_count",
                Upload.arranged_by_hand.is_(False),
            )
        )
    )
    check_graded_copies(
        session,
        exam,
        {p.submission_id for u in split_again for p in u.pages if p.submission_id is not None},
        delete_grades,
    )
    audit.record(
        session,
        entity=exam,
        action="edited",
        payload={
            **audit.changes(
                old={"pages_per_copy": exam.pages_per_copy},
                new={"pages_per_copy": pages_per_copy},
            ),
            **({"regions_deleted": len(beyond)} if beyond else {}),
        },
    )
    for region in beyond:  # the copies' replacements of them go too (database)
        session.delete(instance=region)
    exam.pages_per_copy = pages_per_copy
    for upload in split_again:
        _split_again(session, upload, pages_per_copy)
    answer_sheets.sync(session, exam)


def _split_again(session: Session, upload: Upload, pages_per_copy: int) -> None:
    live: list[Page] = sorted(
        (page for page in upload.pages if not page.set_aside), key=lambda page: page.position
    )
    for old in {page.submission for page in live if page.submission is not None}:
        session.delete(instance=old)
    session.flush()
    for group in arrange.split_by_count(count=len(live), per_copy=pages_per_copy):
        copy = Submission(exam_id=upload.exam_id, form_id=upload.form_id)
        session.add(instance=copy)
        for index in group:
            live[index].submission = copy


# ---- Arranging by hand (the page strip) ------------------------------------------------


def arrange_strip(
    session: Session, exam_id: int, strip: Strip, delete_grades: bool = False
) -> None:
    """Store the page strip as the teacher arranged it: the order of the pages, their copies,
    turns and which are set aside (domain/strip.py has the rules). Copies left without pages
    are deleted; new copies (also those named by an id deleted meanwhile) get the variant of
    the copy their first page came from. Stacks whose copies changed are marked as arranged
    by hand. Graded copies whose pages change: 409 `copies_graded` unless `delete_grades`
    (turning a page only makes their grades stale)."""
    exam: Exam = get_exam(session, exam_id)
    check_scans_open(session, exam)
    pages: dict[int, Page] = {page.id: page for page in _strip_pages(session, exam)}
    copies: dict[int, Submission] = {
        copy.id: copy
        for copy in session.scalars(
            statement=select(Submission)
            .where(Submission.exam_id == exam.id)
            .options(selectinload(Submission.pages))
        )
    }
    try:
        check_strip(strip, page_ids=set(pages))
    except StripError as error:
        raise ConflictError(code=error.code, message=str(error), ids=[exam.id]) from error
    strip = replace(strip, copies=tuple(c if c in copies else None for c in strip.copies))

    before: dict[int | None, tuple[int, ...]] = {
        copy.id: tuple(page.id for page in copy.pages if not page.set_aside)
        for copy in copies.values()
    }
    set_aside_before: set[int] = {page.id for page in pages.values() if page.set_aside}
    moved: set[int] = changed_pages(before, strip, set_aside_before)
    turned: list[Page] = [
        pages[item.id] for item in strip.pages if pages[item.id].rotation != item.rotation
    ]
    if not moved and not turned and _same_order(strip, pages):
        return
    check_copies_open(page.submission for page in turned if page.submission is not None)
    after: dict[int | None, tuple[int, ...]] = {
        copy_id: tuple(page_ids)
        for copy_id, page_ids in zip(strip.copies, copies_of(strip), strict=True)
        if copy_id is not None
    }
    check_graded_copies(
        session,
        exam,
        [
            copy_id
            for copy_id, page_ids in before.items()
            if copy_id is not None and after.get(copy_id) != page_ids
        ],
        delete_grades,
    )

    targets: list[Submission] = [
        copies[copy_id] if copy_id is not None else _new_copy(session, exam, pages[first[0]])
        for copy_id, first in zip(strip.copies, copies_of(strip), strict=True)
    ]
    slots: list[int] = sorted(page.position for page in pages.values())
    for slot, item in zip(slots, strip.pages, strict=True):
        page: Page = pages[item.id]
        page.position = slot
        if page.rotation != item.rotation:
            page.rotation, page.auto_rotated = item.rotation, False  # the teacher decided
        page.set_aside = item.copy is None
        page.submission = targets[item.copy] if item.copy is not None else None
    for upload in {pages[page_id].upload for page_id in moved}:
        upload.arranged_by_hand = True
    session.flush()
    kept: set[int] = {copy_id for copy_id in strip.copies if copy_id is not None}
    for copy_id, copy in copies.items():
        if copy_id not in kept:
            session.delete(instance=copy)  # no pages left
    audit.record(
        session,
        entity=exam,
        action="strip_arranged",
        payload={
            "copies": {"from": len(copies), "to": len(strip.copies)},
            "pages_changed": len(moved),
            "turned": len(turned),
            "set_aside": sum(
                page.id not in set_aside_before for page in pages.values() if page.set_aside
            ),
            "brought_back": sum(
                page_id in set_aside_before and not pages[page_id].set_aside for page_id in pages
            ),
        },
    )
    answer_sheets.sync(session, exam)
    session.commit()


def check_turned_pages(session: Session, exam_id: int) -> None:
    """The teacher looked at the pages TRACE turned: they aren't pointed out any more."""
    exam: Exam = get_exam(session, exam_id)
    check_scans_open(session, exam)
    turned: int = rows_changed(
        session,
        statement=update(Page)
        .where(Page.exam_id == exam.id, Page.auto_rotated.is_(True))
        .values(auto_rotated=False),
    )
    if turned:
        audit.record(session, entity=exam, action="turned_pages_checked", payload={"pages": turned})
    session.commit()


def _strip_pages(session: Session, exam: Exam) -> list[Page]:
    """The pages the strip shows: those of prepared uploads, in strip order."""
    return list(
        session.scalars(
            statement=select(Page)
            .join(Upload, Upload.id == Page.upload_id)
            .where(Page.exam_id == exam.id, Upload.split_method.is_not(None))
            .order_by(Page.position, Page.id)
        )
    )


def _same_order(strip: Strip, pages: dict[int, Page]) -> bool:
    """Whether the strip keeps the pages in their stored order (`pages` is in that order)."""
    return [item.id for item in strip.pages] == list(pages)


def _new_copy(session: Session, exam: Exam, first: Page) -> Submission:
    """A copy cut off another keeps its variant; else its first page's stack gives it."""
    form_id: int | None = (
        first.submission.form_id if first.submission is not None else first.upload.form_id
    )
    copy = Submission(exam_id=exam.id, form_id=form_id)
    session.add(instance=copy)
    return copy


# ---- Deleting ---------------------------------------------------------------------------


def delete_uploads(
    session: Session, data_dir: DataDir, upload_ids: Sequence[int], delete_grades: bool = False
) -> None:
    """Delete the uploads with their pages and files; copies left without pages go too. All
    or none; not while one is being rendered (cancel that first). Graded copies with pages
    in them: 409 `copies_graded` unless `delete_grades`."""
    uploads: list[Upload] = get_all(session, model=Upload, ids=upload_ids, what="upload")
    for upload in uploads:
        check_scans_open(session, upload.exam)
        check_graded_copies(
            session,
            upload.exam,
            {p.submission_id for p in upload.pages if p.submission_id is not None},
            delete_grades,
        )
    processing: list[int] = [u.id for u in uploads if u.status == UploadStatus.PROCESSING]
    if processing:
        raise ConflictError(
            code="upload_processing",
            message="These uploads are being processed: cancel that first",
            ids=processing,
        )
    files: list[tuple[Path, int, list[int]]] = [
        (_file_of(data_dir, upload), upload.exam_id, [page.id for page in upload.pages])
        for upload in uploads
    ]
    exam_ids: set[int] = {upload.exam_id for upload in uploads}
    for upload in uploads:
        audit.record(
            session,
            entity=upload,
            action="deleted",
            payload={"kind": upload.kind, "pages": upload.page_count},
        )
        session.delete(instance=upload)
    session.flush()
    session.execute(
        statement=delete(Submission).where(
            Submission.exam_id.in_(exam_ids),
            ~exists().where(Page.submission_id == Submission.id),
        )
    )
    session.commit()
    # Only now: if TRACE stops in between, the startup clean-up removes the pages.
    for path, exam_id, page_ids in files:
        scan_files.remove_scan(path)
        scan_files.remove_pages(data_dir, exam_id, page_ids)


def remove_unused_files(session: Session, data_dir: DataDir) -> int:
    """At startup: delete the page files that belong to no upload any more."""
    return scan_files.remove_unused(
        data_dir,
        page_ids=set(session.scalars(statement=select(Page.id))),
    )


# ---- Files and checks -------------------------------------------------------------------


def page_file(session: Session, data_dir: DataDir, page_id: int, thumbnail: bool) -> Path:
    """The rendered image of a page (or its thumbnail); 404 until it's rendered."""
    page: Page | None = session.get(entity=Page, ident=page_id)
    if page is None or not page.rendered:
        raise NotFoundError(what="page", id=page_id)
    path: Path = (
        data_dir.page_thumbnail(page.exam_id, page.id)
        if thumbnail
        else data_dir.page_image(page.exam_id, page.id)
    )
    if not path.is_file():
        raise NotFoundError(what="page", id=page_id)
    return path


def check_scans_open(session: Session, exam: Exam) -> None:
    """Scans change only between "Start scans" and grading, while class and module are
    active."""
    if exam.status == ExamStatus.SETUP:
        raise ConflictError(
            code="scans_not_started",
            message=f"Start the scans of exam {exam.exam_code} first",
            ids=[exam.id],
        )
    check_before_grading(session, exam)  # 409 exam_locked, class_archived, module_archived


def _active_students(session: Session, exam: Exam) -> int:
    return (
        session.scalar(
            statement=select(func.count(Student.id)).where(
                Student.class_id == exam.course.class_id, Student.left_at.is_(None)
            )
        )
        or 0
    )
