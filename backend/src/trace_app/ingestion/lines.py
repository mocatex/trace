"""Printed straight lines on a scan: box borders, ruled lines, grids (handwriting hardly has
long straight runs). The blank check leaves them out; the name reader cuts inside them."""

from typing import Final

import numpy as np

LINE_LENGTH: Final[float] = 8.0
"""mm: a straight run at least this long is a printed line (a border, a ruled line, a grid);
handwriting hardly has one."""
LINE_SLACK: Final[float] = 0.15
"""mm a line may wander across its direction (the scan's tilt) and still count as one run."""
LINE_WIDTH: Final[float] = 0.4
"""mm on either side of a line left out with it: its blurred edge."""


def straight_lines(dark: np.ndarray, dpi: int) -> np.ndarray:
    """The dark pixels in long horizontal or vertical runs, with their edges."""
    across, down = line_pixels(dark, dpi)
    width: int = max(1, round(LINE_WIDTH * dpi / 25.4))
    return widen(across, width, axis=0) | widen(down, width, axis=1)


def line_pixels(dark: np.ndarray, dpi: int) -> tuple[np.ndarray, np.ndarray]:
    """The dark pixels in long horizontal runs, and those in long vertical runs."""
    per_mm: float = dpi / 25.4
    length: int = round(LINE_LENGTH * per_mm)
    slack: int = max(1, round(LINE_SLACK * per_mm))
    across: np.ndarray = in_runs(widen(dark, slack, axis=0), length)
    down: np.ndarray = in_runs(widen(dark, slack, axis=1).T, length).T
    return across, down


def in_runs(mask: np.ndarray, length: int) -> np.ndarray:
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


def widen(mask: np.ndarray, by: int, axis: int) -> np.ndarray:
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
