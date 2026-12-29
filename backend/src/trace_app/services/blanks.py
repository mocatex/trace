"""Blank answers (spec §4.4): not sent to the AI; 0 points and a `blank` flag.

How much is written in an image answer (ingestion/blank.py) is measured the first time it's
needed (the outlier check, "What the AI sees", grading) and stored with what it was measured
on, so it's measured again only after a change: a moved region, a turned page, a new mask.
An answer is blank if the teacher said so, else if less than BLANK_INK is written in it. The
teacher's choice stays whatever TRACE measures later; choosing what TRACE measured clears it.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.engine import end_transaction
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam
from trace_app.db.models.scan import Page
from trace_app.ingestion.blank import BLANK_INK, METHOD, written_ink
from trace_app.ingestion.crops import MARGIN, upright
from trace_app.ingestion.pdf import RENDER_DPI
from trace_app.services import audit
from trace_app.services.answer_sheets import Answer, Part, answer_of
from trace_app.services.released import check_copies_open
from trace_app.services.scans import check_scans_open
from trace_app.storage.data_dir import DataDir


def measure(session: Session, data_dir: DataDir, answers: Sequence[Answer]) -> None:
    """Measures every image answer whose pictures changed since it was last measured (about
    65 ms each) and updates `is_blank` where the teacher hasn't chosen. An answer on a page
    whose picture is missing (deleted by hand) stays as it is, to be measured once it's back.
    Measures outside the transaction (`end_transaction`); commits if anything changed."""
    todo: list[tuple[Answer, str | None]] = [
        (answer, version)
        for answer in answers
        if answer.sheet.content_type == "image"
        and (version := ink_version(answer)) != answer.sheet.ink_version
    ]
    if not todo:
        return
    parts: list[tuple[int, Part]] = [
        (a.sheet.id, part) for a, version in todo if version is not None for part in a.parts
    ]
    end_transaction(session)  # the measuring takes a moment: others may write meanwhile
    ink, unreadable = _ink(data_dir, parts)
    # As they are now: the teacher may have chosen meanwhile, or the copy changed (its
    # answer sheets deleted: not stored). Results measured on an older picture are stored
    # with that picture's version, so they're measured again when next needed.
    current: set[int] = {
        sheet.id
        for sheet in session.scalars(
            statement=select(AnswerSheet)
            .where(AnswerSheet.id.in_([answer.sheet.id for answer, _ in todo]))
            .execution_options(populate_existing=True)
        )
    }
    for answer, version in todo:
        sheet: AnswerSheet = answer.sheet
        if sheet.id in unreadable or sheet.id not in current:
            continue
        sheet.ink = None if version is None else ink.get(sheet.id, 0.0)
        sheet.ink_version = version
        if sheet.blank_choice is None:
            sheet.is_blank = measured_blank(sheet)
    session.commit()


def ink_version(answer: Answer) -> str | None:
    """What the answer's ink is measured on: the versions of its pictures and the method.
    None if it can't be measured: no region yet, or a part on a page the copy lacks."""
    versions: list[str | None] = [part.version for part in answer.parts]
    if not versions or None in versions:
        return None
    digest: str = hashlib.sha256(json.dumps([METHOD, versions]).encode()).hexdigest()
    return digest[:12]


def measured_blank(sheet: AnswerSheet) -> bool:
    """What TRACE makes of the answer, without the teacher's choice."""
    return sheet.ink is not None and sheet.ink < BLANK_INK


def set_blank(session: Session, data_dir: DataDir, sheet_id: int, blank: bool) -> Answer:
    """The teacher's choice: blank (not sent to the AI) or not. Only while the scans are
    open (later, in the review). 404 if there's no such sheet."""
    answer: Answer = answer_of(session, sheet_id)
    sheet: AnswerSheet = answer.sheet
    measure(session, data_dir, [answer])
    # After measuring, in the transaction that stores the choice.
    check_scans_open(session, session.get_one(entity=Exam, ident=sheet.submission.exam_id))
    check_copies_open([sheet.submission])
    choice: bool | None = None if blank == measured_blank(sheet) else blank
    if (sheet.blank_choice, sheet.is_blank) == (choice, blank):
        return answer
    sheet.blank_choice = choice
    sheet.is_blank = blank
    audit.record(
        session,
        entity=sheet,
        action="blank_set",
        payload={"blank": blank, "ink": None if sheet.ink is None else round(sheet.ink, 2)},
    )
    session.commit()
    return answer


def _ink(data_dir: DataDir, parts: Sequence[tuple[int, Part]]) -> tuple[dict[int, float], set[int]]:
    """Sheet id → mm² written in its parts, each page opened once; and the sheets with a part
    on a page whose picture is missing."""
    by_page: defaultdict[int, list[tuple[int, Part]]] = defaultdict(list)
    pages: dict[int, Page] = {}
    for sheet_id, part in parts:
        assert part.page is not None  # parts of measurable answers only
        by_page[part.page.id].append((sheet_id, part))
        pages[part.page.id] = part.page
    ink: defaultdict[int, float] = defaultdict(float)
    unreadable: set[int] = set()
    for page_id, on_page in by_page.items():
        page: Page = pages[page_id]
        path: Path = data_dir.page_image(page.exam_id, page.id)
        if not path.is_file():
            unreadable.update(sheet_id for sheet_id, _ in on_page)
            continue
        with Image.open(fp=path) as scanned:
            shown: Image.Image = upright(scanned, page.rotation)
            for sheet_id, part in on_page:
                ink[sheet_id] += written_ink(
                    shown, part.area.rect, part.masks, margin=MARGIN, dpi=RENDER_DPI
                )
    return ink, unreadable
