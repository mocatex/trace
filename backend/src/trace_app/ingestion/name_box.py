"""What the name reader gets from a copy's name box: only what's written inside the printed
frame. The M6 test showed it matters more than the model: with the frame's lines or the printed
label in the picture, far fewer names were read right.

The name box as drawn has some room around the frame (and the cut adds a little more, for a
shifted scan). The picture is straightened first, then the frame is found as its long straight
lines; whatever is left of them along the cut's edges is painted over with the paper's shade.
"""

import itertools
from typing import Final

import numpy as np
from PIL import Image

from trace_app.ingestion.lines import line_pixels, straight_lines, widen

_DARK: Final[int] = 40
"""Grey levels below the paper that count as ink."""
_TILT: Final[float] = 1.0
"""mm a frame's line may drift over its length (a slightly tilted scan) and still count."""
_ACROSS: Final[float] = 0.5
"""A frame's top or bottom line spans at least this share of the picture's width."""
_MIN_HEIGHT: Final[float] = 5.0
"""mm between the top and bottom line for them to be a frame (not one thick line)."""
_EDGE: Final[float] = 1.5
"""mm along the cut's edges where what's left of the frame's lines is painted over (only
there: a tall straight stroke of the writing, the H of "Huber", must stay)."""
_GAP: Final[float] = 1.0
"""mm a printed line may be broken (a weak scan) and still be one line."""
_MAX_TILT: Final[int] = 20
"""Tenths of a degree a scan may sit crooked: the name box is straightened up to that."""
_WRITING: Final[float] = 15.0
"""mm above a single line (a "Name: ______" field) that are read."""


def inside_frame(picture: Image.Image, dpi: int, margin: int) -> Image.Image:
    """The part of `picture` inside its printed frame, straightened, lines painted over.
    `picture` is the name box as drawn plus `margin` pixels around it. The frame is the
    outermost lines within the drawn box: not a neighbour's reaching into the margin, nor a
    tall handwritten stroke in between. Without a frame: above a single line, if there is one;
    otherwise all of it."""
    if picture.width == 0 or picture.height == 0:
        return picture.convert(mode="L")
    paper = int(np.median(np.asarray(picture.convert(mode="L"))))
    gray = np.asarray(_level(picture.convert(mode="L"), paper), dtype=np.int16)
    dark: np.ndarray = gray < paper - _DARK
    top, bottom, left, right = frame(dark, dpi, margin)
    inside: np.ndarray = gray[top:bottom, left:right].copy()
    edge: int = round(_EDGE * dpi / 25.4)
    near_edge = np.ones(inside.shape, dtype=bool)
    near_edge[edge:-edge, edge:-edge] = False
    inside[straight_lines(dark[top:bottom, left:right], dpi) & near_edge] = paper
    return Image.fromarray(inside.clip(0, 255).astype(np.uint8), mode="L")


def frame(dark: np.ndarray, dpi: int, margin: int) -> tuple[int, int, int, int]:
    """Top, bottom, left and right of the frame's inside, in pixels of `dark` (the ink of a
    level name box). Its top and bottom are the two neighbouring long lines whose inside
    covers most of the box as drawn (a neighbour's frame may reach in); its sides are where
    those lines start and end, so a tall handwritten stroke never counts as one. A single
    line low in the box is a "Name: ______" field: what's above it is read. No line: all."""
    across, _ = line_pixels(dark, dpi)
    per_mm: float = dpi / 25.4
    tilt: int = max(1, round(_TILT * per_mm))
    height, width = int(dark.shape[0]), int(dark.shape[1])
    bands = _bands(widen(across, tilt, axis=0).mean(axis=1) >= _ACROSS)
    pairs = [
        (first, second)
        for first, second in itertools.pairwise(bands)
        if second[0] - first[1] >= _MIN_HEIGHT * per_mm
    ]
    if pairs:
        lines = max(pairs, key=lambda p: _overlap((p[0][1], p[1][0]), (margin, height - margin)))
        top, bottom = lines[0][1] - tilt // 2, lines[1][0] + tilt // 2
    elif len(bands) == 1 and bands[0][0] > height / 2:
        lines = (bands[0],)
        top, bottom = max(0, bands[0][0] - round(_WRITING * per_mm)), bands[0][0] + tilt // 2
    else:
        return 0, height, 0, width
    spans: np.ndarray = np.logical_or.reduce([across[a:b].any(axis=0) for a, b in lines])
    pieces = _joined(_bands(spans), gap=round(_GAP * per_mm))
    left, right = max(pieces, key=lambda p: _overlap(p, (margin, width - margin)))
    return top, bottom, left + tilt // 2, right - tilt // 2


def _overlap(a: tuple[int, int], b: tuple[int, int]) -> int:
    return min(a[1], b[1]) - max(a[0], b[0])


def _bands(on: np.ndarray) -> list[tuple[int, int]]:
    """The runs of True as [start, end) pairs."""
    edges = np.flatnonzero(np.diff(np.concatenate(([0], on.astype(np.int8), [0]))))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2], strict=True)]


def _joined(bands: list[tuple[int, int]], gap: int) -> list[tuple[int, int]]:
    """The bands, with those less than `gap` apart joined (a line's gaps from the scan)."""
    joined: list[tuple[int, int]] = []
    for start, end in bands:
        if joined and start - joined[-1][1] < gap:
            joined[-1] = (joined[-1][0], end)
        else:
            joined.append((start, end))
    return joined


def _level(picture: Image.Image, paper: int) -> Image.Image:
    """`picture` turned so its printed lines are level (a scan may sit up to 2° crooked): of
    the angles tried, the one whose rows differ most, as a level line fills one row."""
    small: Image.Image = picture.reduce(factor=2)

    def unevenness(angle: float) -> float:
        dark = 255 - np.asarray(
            small.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=paper),
            dtype=np.float32,
        )
        return float(np.square(np.diff(dark.sum(axis=1))).sum())

    angle: float = max((a / 10 for a in range(-_MAX_TILT, _MAX_TILT + 1)), key=unevenness)
    if angle == 0:
        return picture
    return picture.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=paper)
