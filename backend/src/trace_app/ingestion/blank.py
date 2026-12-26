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
from trace_app.ingestion.lines import straight_lines

BLANK_INK: Final[float] = 1.0
"""mm² of ink: an answer with less inside its regions (about one written letter) is blank."""
METHOD: Final[str] = "ink-1"
"""Part of every measurement's version: a change of the method below measures again."""

_FLOOR: Final[int] = 20
"""Grey levels below the paper that are still paper: scanner noise, show-through."""
_LINE_DARK: Final[int] = 40
"""Grey levels below the paper that count as a line's pixel."""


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
    counted &= ~straight_lines(pixels < paper - _LINE_DARK, dpi)
    mm2_per_pixel: float = (25.4 / dpi) ** 2
    return float(shade[counted].sum()) * mm2_per_pixel
