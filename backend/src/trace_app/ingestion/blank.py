"""Blank answers: how much is written inside an answer's region.

Measured on the test scans (M5 step 5): an empty answer box has 0.0 mm² of ink, a single
letter 1.3 to 2, "5050" 7 to 9, a line of code 14 or more, once long straight lines are left out.
Without leaving them out, a box's printed border alone is more ink than a short answer.

Only straight lines are left out, nothing else printed: where the region holds printed text
(the task of a whole-page region, printed checkboxes), even an empty answer has ink, so it's
never taken for blank. It goes to the AI, which flags a blank answer itself.
"""

from collections.abc import Sequence
from typing import Final

import numpy as np
from PIL import Image

from trace_app.domain.regions import Box, Rect, pixel_box

BLANK_INK: Final[float] = 1.0
"""mm² of ink: an answer with less inside its regions (about one written letter) is blank."""
METHOD: Final[str] = "ink-1"
"""Part of every measurement's version: a change of the method below measures again."""

_FLOOR: Final[int] = 20
"""Grey levels below the paper that are still paper: scanner noise, show-through."""
_LINE_DARK: Final[int] = 40
"""Grey levels below the paper that count as a line's pixel."""
_LINE_LENGTH: Final[float] = 8.0
"""mm: a straight run at least this long is a printed line (a border, a ruled line, a grid);
handwriting hardly has one."""
_LINE_SLACK: Final[float] = 0.15
"""mm a line may wander across its direction (the scan's tilt) and still count as one run."""
_LINE_WIDTH: Final[float] = 0.4
"""mm on either side of a line left out with it: its blurred edge."""


def written_ink(
    page: Image.Image, area: Rect, masks: Sequence[Rect], margin: int, dpi: int
) -> float:
    """mm² of ink inside `area` of an upright page: the shade of every pixel darker than the
    paper, summed. Long straight lines don't count, nor the masks (each grown by `margin`,
    in pixels, as they're hidden from the AI)."""
    box: Box = pixel_box(area, page.width, page.height)
    pixels = np.asarray(
        page.crop(box=(box.left, box.top, box.right, box.bottom)).convert(mode="L"),
        dtype=np.int16,
    )
    counted = np.ones(pixels.shape, dtype=bool)
    for mask in masks:
        hidden: Box | None = pixel_box(mask, page.width, page.height, margin).intersection(box)
        if hidden is not None:
            inside: Box = hidden.moved(dx=-box.left, dy=-box.top)
            counted[inside.top : inside.bottom, inside.left : inside.right] = False
    if not counted.any():
        return 0.0
    paper = int(np.median(pixels[counted]))
    shade = np.clip(paper - _FLOOR - pixels, 0, None) / max(paper - _FLOOR, 1)
    counted &= ~_straight_lines(pixels < paper - _LINE_DARK, dpi)
    mm2_per_pixel: float = (25.4 / dpi) ** 2
    return float(shade[counted].sum()) * mm2_per_pixel


def _straight_lines(dark: np.ndarray, dpi: int) -> np.ndarray:
    """The dark pixels in long horizontal or vertical runs, with their edges."""
    per_mm: float = dpi / 25.4
    length: int = round(_LINE_LENGTH * per_mm)
    slack: int = max(1, round(_LINE_SLACK * per_mm))
    width: int = max(1, round(_LINE_WIDTH * per_mm))
    across: np.ndarray = _in_runs(_widen(dark, slack, axis=0), length)
    down: np.ndarray = _in_runs(_widen(dark, slack, axis=1).T, length).T
    return _widen(across, width, axis=0) | _widen(down, width, axis=1)


def _in_runs(mask: np.ndarray, length: int) -> np.ndarray:
    """The pixels inside a run of at least `length` set pixels in their row."""
    height, width = mask.shape
    if width < length:
        return np.zeros_like(mask)
    counts = np.zeros((height, width + 1), dtype=np.int32)
    np.cumsum(mask, axis=1, out=counts[:, 1:])
    full = counts[:, length:] - counts[:, :-length] == length  # [x, x + length) all set
    starts = np.zeros((height, width + 1), dtype=np.int32)
    starts[:, : width - length + 1] += full
    starts[:, length:] -= full
    return np.cumsum(starts[:, :width], axis=1) > 0


def _widen(mask: np.ndarray, by: int, axis: int) -> np.ndarray:
    """The mask grown by `by` pixels both ways along `axis` (0: up and down)."""
    out: np.ndarray = mask.copy()
    for step in range(1, by + 1):
        if axis == 0:
            out[step:] |= mask[:-step]
            out[:-step] |= mask[step:]
        else:
            out[:, step:] |= mask[:, :-step]
            out[:, :-step] |= mask[:, step:]
    return out
