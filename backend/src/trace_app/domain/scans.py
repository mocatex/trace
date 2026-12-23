"""Rules for scans: what may be uploaded, and the checks shown with the copies."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

MAX_FILE_BYTES: int = 500 * 1024 * 1024
"""Per PDF: a class of 30 with 6 pages, scanned in colour at 300 dpi, is about 200 MB."""
MAX_PAGES: int = 1000
"""Per PDF."""
MAX_PAGES_PER_COPY: int = 50


class UploadStatus(StrEnum):
    PROCESSING = "processing"
    """Its pages are being rendered (or wait for it, or are paused)."""
    READY = "ready"
    """Rendered and split into copies."""
    STOPPED = "stopped"
    """Its rendering failed or was cancelled: delete it and upload it again."""


class WarningCode(StrEnum):
    COPY_PAGE_COUNT = "copy_page_count"
    """These copies have another number of pages than printed (extra sheet, missing page,
    or the split went wrong)."""
    FEWER_COPIES = "fewer_copies"
    """Fewer copies than students in the class: absent, or not scanned yet."""
    MORE_COPIES = "more_copies"
    """More copies than students: a copy split in two, or a stack uploaded twice."""


@dataclass(frozen=True)
class CopyPages:
    id: int
    pages: int
    """Without the pages set aside."""


@dataclass(frozen=True)
class ScanWarning:
    code: WarningCode
    ids: tuple[int, ...] = ()
    """The copies it's about."""
    count: int = 0
    """How many: missing or extra copies."""


def warnings(
    copies: Sequence[CopyPages], pages_per_copy: int | None, students: int
) -> list[ScanWarning]:
    """What the teacher should look at before going on. Nothing while there are no copies."""
    if not copies:
        return []
    found: list[ScanWarning] = []
    if pages_per_copy is not None:
        odd: tuple[int, ...] = tuple(copy.id for copy in copies if copy.pages != pages_per_copy)
        if odd:
            found.append(ScanWarning(code=WarningCode.COPY_PAGE_COUNT, ids=odd))
    if len(copies) < students:
        found.append(ScanWarning(code=WarningCode.FEWER_COPIES, count=students - len(copies)))
    elif len(copies) > students:
        found.append(ScanWarning(code=WarningCode.MORE_COPIES, count=len(copies) - students))
    return found
