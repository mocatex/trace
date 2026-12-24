"""The page strip as the teacher arranges it (spec §4.2, manual path): which pages form which
copy, in which order, turned how, and which are set aside.

The Scans step sends the whole strip after every change (turn, cut, join, move, set aside,
bring back), so one set of rules checks them all, and Undo simply sends the strip from before.
"""

from collections.abc import Mapping, Set
from dataclasses import dataclass

ROTATIONS: frozenset[int] = frozenset({0, 90, 180, 270})


@dataclass(frozen=True)
class StripPage:
    id: int
    rotation: int
    """Degrees clockwise."""
    copy: int | None
    """Index into `Strip.copies`; None: set aside."""


@dataclass(frozen=True)
class Strip:
    copies: tuple[int | None, ...]
    """The copies in strip order: an existing copy's id, or None for a new one. An id that
    doesn't exist any more also makes a new copy: Undo after joining two copies sends the
    joined copy, deleted meanwhile."""
    pages: tuple[StripPage, ...]
    """Every page of the strip in order, set-aside pages at their place."""


class StripError(ValueError):
    """`code`: strip_changed (other pages or copies than stored: reload) or strip_invalid."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code: str = code


def check_strip(strip: Strip, page_ids: Set[int]) -> None:
    """`page_ids`: the pages of the strip as stored (those of prepared uploads). A copy is one
    piece: only set-aside pages may lie between its pages. Raises StripError."""
    ids: list[int] = [page.id for page in strip.pages]
    if len(ids) != len(set(ids)) or set(ids) != page_ids:
        raise StripError(
            code="strip_changed",
            message="The strip has other pages now (an upload was added or deleted): reload",
        )
    existing: list[int] = [copy for copy in strip.copies if copy is not None]
    if len(existing) != len(set(existing)):
        raise StripError(code="strip_invalid", message="A copy can't come twice")
    if any(page.rotation not in ROTATIONS for page in strip.pages):
        raise StripError(code="strip_invalid", message="Pages turn by 0, 90, 180 or 270 degrees")
    following: int = 0  # the copy whose first page may come next
    current: int | None = None
    for page in strip.pages:
        if page.copy is None or page.copy == current:
            continue
        if page.copy != following:
            raise StripError(
                code="strip_invalid", message="The copies must be in order, each in one piece"
            )
        current, following = page.copy, following + 1
    if following != len(strip.copies):
        raise StripError(code="strip_invalid", message="Every copy needs at least one page")


def copies_of(strip: Strip) -> list[tuple[int, ...]]:
    """The pages of each copy (without those set aside), in order."""
    copies: list[list[int]] = [[] for _ in strip.copies]
    for page in strip.pages:
        if page.copy is not None:
            copies[page.copy].append(page.id)
    return [tuple(pages) for pages in copies]


def changed_pages(
    before: Mapping[int | None, tuple[int, ...]], strip: Strip, set_aside_before: Set[int]
) -> set[int]:
    """The pages whose copy changed: in a copy that gained, lost or reordered pages (or is new,
    or gone), set aside or brought back. Turning a page changes nothing here.

    `before`: each existing copy's pages in order (key: its id).
    """
    after: dict[int | None, tuple[int, ...]] = {}
    changed: set[int] = set()
    for copy, pages in zip(strip.copies, copies_of(strip), strict=True):
        if copy is None:
            changed.update(pages)  # a new copy
        else:
            after[copy] = pages
    for copy in before.keys() | after.keys():
        old, new = before.get(copy, ()), after.get(copy, ())
        if old != new:
            changed.update(old, new)
    set_aside_now: set[int] = {page.id for page in strip.pages if page.copy is None}
    changed.update(set_aside_now ^ set_aside_before)
    return changed
