"""Regions: where an exercise's answer is on a copy's pages, and what is hidden from the AI.

A region is a rectangle on one page of a copy, in fractions of the page as shown (after its
rotation): `x` and `y` from the top left, everything from 0 to 1. So one region fits every
copy's page, whatever size its scan has.

Three kinds: an exercise's answer, a mask (something the AI must not see), and the name box
(at most one per form: the AI never sees it either, and the Students step shows it cut from
each copy to match the copy with a student).

The form's template regions apply to every copy. A copy can have its own regions: one that
replaces a template region for that copy (a scan that sits differently), or an extra one
(an answer that runs onto an extra sheet, a name written in the margin).

Without page markers TRACE can't correct how a scan is shifted, so every region is cut with
a margin around it (`MARGIN_MM`). Masks grow by the margin too, so a shifted name stays
hidden.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import ceil, floor
from typing import Final, Literal

type RegionKind = Literal["answer", "mask", "name"]

HIDDEN: Final[frozenset[RegionKind]] = frozenset({"mask", "name"})
"""The kinds the AI never sees: blacked out in every picture cut from the page."""

MARGIN_MM: Final[float] = 5.0
"""Added on every side of a region when it's cut. The test scans shift pages by up to
2.5 mm and tilt them by up to 0.35°: at most 3.5 mm at a box's corner."""
_MM_PER_INCH: Final[float] = 25.4
_TOLERANCE: Final[float] = 1e-6
"""Rounding: a region ending at 1.0000000001 still lies on the page."""


class RegionOutsideError(ValueError):
    """A rectangle that isn't on the page, or has no area."""


@dataclass(frozen=True)
class Rect:
    """A rectangle on a page, in fractions of its width and height (0 to 1, from the top
    left)."""

    x: float
    y: float
    width: float
    height: float

    def __post_init__(self) -> None:
        if not (
            self.x >= 0
            and self.y >= 0
            and self.width > 0
            and self.height > 0
            and self.x + self.width <= 1 + _TOLERANCE
            and self.y + self.height <= 1 + _TOLERANCE
        ):
            raise RegionOutsideError(f"Not a rectangle on the page: {self}")

    @classmethod
    def clamped(cls, x: float, y: float, width: float, height: float) -> Rect:
        """The part of the rectangle that lies on the page, e.g. after it was dragged over
        an edge. RegionOutsideError if nothing of it does."""
        left, top = max(0.0, x), max(0.0, y)
        right, bottom = min(1.0, x + width), min(1.0, y + height)
        return cls(x=left, y=top, width=right - left, height=bottom - top)


@dataclass(frozen=True)
class Box:
    """A rectangle in pixels: left and top included, right and bottom excluded (as PIL's
    `crop` takes it)."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top

    def intersection(self, other: Box) -> Box | None:
        """The part both cover; None if they don't overlap."""
        left, top = max(self.left, other.left), max(self.top, other.top)
        right, bottom = min(self.right, other.right), min(self.bottom, other.bottom)
        return Box(left, top, right, bottom) if left < right and top < bottom else None

    def moved(self, dx: int, dy: int) -> Box:
        return Box(self.left + dx, self.top + dy, self.right + dx, self.bottom + dy)


def margin_pixels(dpi: int, mm: float = MARGIN_MM) -> int:
    """The margin in pixels of a page rendered at `dpi`: 5 mm at 200 dpi are 39 pixels."""
    return round(mm / _MM_PER_INCH * dpi)


def shown_size(width: int, height: int, rotation: int) -> tuple[int, int]:
    """Width and height of a page as shown: a page turned by 90 or 270 degrees lies on its
    side."""
    return (height, width) if rotation in {90, 270} else (width, height)


def pixel_box(rect: Rect, width: int, height: int, margin: int = 0) -> Box:
    """The rectangle in pixels on a page of `width` x `height` (as shown), grown by `margin`
    pixels on every side and kept on the page. Partly covered pixels count, so nothing at
    the region's edge is lost."""
    return Box(
        left=max(0, floor(rect.x * width) - margin),
        top=max(0, floor(rect.y * height) - margin),
        right=min(width, ceil((rect.x + rect.width) * width) + margin),
        bottom=min(height, ceil((rect.y + rect.height) * height) + margin),
    )


# ---- Which regions apply to a copy ------------------------------------------------------


@dataclass(frozen=True)
class Area:
    """A region as the rules need it."""

    id: int
    kind: RegionKind
    exercise_id: int | None
    """The answer's exercise; None for a mask or the name box."""
    page: int
    """The page's place in its copy: 1, 2, …; set-aside pages don't count."""
    rect: Rect
    replaces_id: int | None = None
    """For a copy's own region: the template region it replaces for that copy."""


def areas_of_copy(template: Iterable[Area], own: Iterable[Area]) -> list[Area]:
    """The regions that apply to one copy: the template's, without those the copy replaces,
    and the copy's own."""
    own_list: list[Area] = list(own)
    replaced: set[int] = {a.replaces_id for a in own_list if a.replaces_id is not None}
    return [a for a in template if a.id not in replaced] + own_list


def answer_areas(areas: Iterable[Area], exercise_id: int) -> list[Area]:
    """An exercise's answer regions, in reading order (page, then top to bottom, left to
    right): an answer can run over several pages or onto an extra sheet."""
    return sorted(
        (a for a in areas if a.kind == "answer" and a.exercise_id == exercise_id),
        key=lambda a: (a.page, a.rect.y, a.rect.x),
    )


def masks_on(areas: Sequence[Area], page: int) -> list[Rect]:
    """What must be hidden on one page of a copy: its masks and the name box."""
    return [a.rect for a in areas if a.kind in HIDDEN and a.page == page]


def name_boxes(areas: Iterable[Area]) -> list[Area]:
    """The name box among the regions that apply to one copy (or a form's template): at most
    one is allowed, so more than one means the save must be refused."""
    return [a for a in areas if a.kind == "name"]


# ---- The outlier check ------------------------------------------------------------------


def uncovered_pages(areas: Iterable[Area], pages: int, printed: int | None) -> list[int]:
    """The copy's pages after the printed ones (an extra sheet) that no answer region covers:
    what's written there doesn't reach the AI."""
    covered: set[int] = {a.page for a in areas if a.kind == "answer"}
    first: int = (printed or pages) + 1
    return [page for page in range(first, pages + 1) if page not in covered]
