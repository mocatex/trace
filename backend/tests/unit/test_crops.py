"""Cutting answers out of pages (ingestion/crops.py)."""

import itertools
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from trace_app.domain.regions import Rect
from trace_app.ingestion.crops import MARGIN, cut, upright

A4_MM: tuple[float, float] = (210.0, 297.0)
A4_PIXELS: tuple[int, int] = (1654, 2339)
"""An A4 page rendered at 200 dpi, as TRACE renders scans."""
PX_PER_MM: float = A4_PIXELS[0] / A4_MM[0]
LAYOUT: Path = Path(__file__).parents[1] / "fixtures" / "exams" / "test1.layout"


def dark(image: Image.Image) -> np.ndarray:
    return np.asarray(image.convert(mode="L")) < 128


def test_upright_turns_clockwise_without_loss() -> None:
    page = Image.new(mode="L", size=(3, 2), color=255)
    page.putpixel(xy=(0, 0), value=0)  # top left
    turned: Image.Image = upright(page, rotation=90)
    assert turned.size == (2, 3)
    assert turned.getpixel(xy=(1, 0)) == 0  # top right after a quarter turn clockwise
    assert upright(page, rotation=180).getpixel(xy=(2, 1)) == 0
    assert upright(page, rotation=270).getpixel(xy=(0, 2)) == 0
    assert upright(page, rotation=0) is page


def test_cut_takes_the_area_with_its_margin() -> None:
    page = Image.new(mode="L", size=(1000, 2000), color=255)
    crop: Image.Image = cut(page, Rect(x=0.1, y=0.2, width=0.5, height=0.25), margin=10)
    assert crop.size == (520, 520)  # 500 x 500 pixels, 10 more on every side
    at_the_edge: Image.Image = cut(page, Rect(x=0, y=0, width=0.1, height=0.1), margin=10)
    assert at_the_edge.size == (110, 210)  # nothing beyond the page


def test_masks_are_blacked_out_with_their_margin_only_where_they_meet_the_crop() -> None:
    page = Image.new(mode="RGB", size=(1000, 1000), color="white")
    crop: Image.Image = cut(
        page,
        Rect(x=0.1, y=0.1, width=0.4, height=0.4),  # pixels 100-500, crop 90-510
        masks=[
            Rect(x=0.3, y=0.3, width=0.1, height=0.1),  # 300-400, blacked 290-410
            Rect(x=0.8, y=0.8, width=0.1, height=0.1),  # far away
        ],
        margin=10,
    )
    hidden: np.ndarray = dark(crop)
    rows, columns = np.nonzero(hidden)
    assert (rows.min(), rows.max(), columns.min(), columns.max()) == (200, 319, 200, 319)
    assert hidden.sum() == 120 * 120
    assert page.getpixel(xy=(350, 350)) == (255, 255, 255)  # the page itself is unchanged


def answer_boxes() -> list[tuple[str, Rect]]:
    """The answer boxes of the test exam, as LaTeX placed them (mm from the top left)."""
    boxes: list[tuple[str, Rect]] = []
    for line in LAYOUT.read_text().splitlines():
        kind, _, label, x, y, w, h = line.split(";")
        if kind == "answer":
            boxes.append(
                (
                    label,
                    Rect(
                        x=float(x) / A4_MM[0],
                        y=float(y) / A4_MM[1],
                        width=float(w) / A4_MM[0],
                        height=float(h) / A4_MM[1],
                    ),
                )
            )
    return boxes


@pytest.mark.parametrize(("label", "box"), answer_boxes())
def test_the_margin_holds_the_worst_shift_of_the_test_scans(label: str, box: Rect) -> None:
    """The test scans (dev_scans.py) shift a page by up to 15 pixels at 150 dpi (2.5 mm) and
    tilt it by up to 0.35°. In each of the four worst cases the whole frame of the box lies
    inside its crop, at least 1 mm from the crop's edge."""
    del label  # in the test's name only
    page = Image.new(mode="L", size=A4_PIXELS, color=255)
    left, top = box.x * A4_PIXELS[0], box.y * A4_PIXELS[1]
    ImageDraw.Draw(im=page).rectangle(
        xy=(left, top, left + box.width * A4_PIXELS[0], top + box.height * A4_PIXELS[1]),
        outline=0,
        width=2,  # 0.5 pt at 200 dpi
    )
    shift: int = round(2.54 * PX_PER_MM)
    for tilt, dx, dy in itertools.product((-0.35, 0.35), (-shift, shift), (-shift, shift)):
        scanned: Image.Image = page.rotate(
            angle=tilt, resample=Image.Resampling.BICUBIC, translate=(dx, dy), fillcolor=255
        )
        frame: np.ndarray = dark(cut(scanned, box))
        assert frame.sum() == dark(scanned).sum(), "part of the frame was cut off"
        rows, columns = np.nonzero(frame)
        spare: int = min(
            rows.min(),
            columns.min(),
            frame.shape[0] - 1 - rows.max(),
            frame.shape[1] - 1 - columns.max(),
        )
        assert spare >= PX_PER_MM, f"only {spare} pixels to spare (tilt {tilt}, {dx}, {dy})"
    assert MARGIN == 39
