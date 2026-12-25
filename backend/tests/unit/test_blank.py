"""How much is written inside an answer's region (ingestion/blank.py), on drawn pages."""

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from trace_app.dev_scans import FONTS_DIR
from trace_app.domain.regions import Rect
from trace_app.ingestion.blank import BLANK_INK, written_ink

DPI = 200
MM = DPI / 25.4
PAGE = (round(210 * MM), round(297 * MM))
AREA = Rect(x=0.1, y=0.3, width=0.8, height=0.3)
"""The answer region: 168 x 89 mm in the middle of the page."""
BOX = (round(25 * MM), round(94 * MM), round(185 * MM), round(175 * MM))
"""A printed answer box inside the region, 4 mm in from its sides."""
MARGIN = round(5 * MM)


def paper(tone: int = 245) -> Image.Image:
    """A scanned empty page: paper tone with scanner noise."""
    noise = np.random.default_rng(seed=7).normal(0.0, 3.5, size=(PAGE[1], PAGE[0]))
    return Image.fromarray(np.clip(tone + noise, 0, 255).astype(np.uint8))


def with_box(page: Image.Image, tilt: float = 0.0) -> Image.Image:
    """The answer box printed on the page (a 0.3 mm border), the scan tilted by `tilt`°."""
    draw = ImageDraw.Draw(im=page)
    draw.rectangle(xy=BOX, outline=30, width=2)
    return page.rotate(angle=tilt, resample=Image.Resampling.BICUBIC, fillcolor=245)


def write(page: Image.Image, text: str, at_mm: tuple[float, float], size_mm: float = 5) -> None:
    font = ImageFont.truetype(
        font=str(FONTS_DIR / "ComicNeue-Regular.otf"), size=round(size_mm * MM)
    )
    position = (round(at_mm[0] * MM), round(at_mm[1] * MM))
    ImageDraw.Draw(im=page).text(xy=position, text=text, fill=40, font=font)


def ink(page: Image.Image, masks: tuple[Rect, ...] = ()) -> float:
    return written_ink(page, AREA, masks, margin=MARGIN, dpi=DPI)


@pytest.mark.parametrize("tilt", [0.0, 0.35, -0.35])
def test_an_empty_box_has_no_ink_however_its_scan_is_tilted(tilt: float) -> None:
    assert ink(with_box(paper(), tilt)) == pytest.approx(0.0, abs=0.05)


@pytest.mark.parametrize("tone", [225, 245, 255])
def test_the_paper_tone_isnt_ink(tone: int) -> None:
    assert ink(paper(tone)) == pytest.approx(0.0, abs=0.05)


@pytest.mark.parametrize("text", ["x", "5050", "int alter = 17;"])
def test_anything_written_in_the_box_is_more_than_blank(text: str) -> None:
    page: Image.Image = with_box(paper())
    write(page, text, at_mm=(40, 110))

    assert ink(page) >= BLANK_INK


def test_a_longer_answer_has_more_ink() -> None:
    short, long = with_box(paper()), with_box(paper())
    write(short, "x", at_mm=(40, 110))
    write(long, "for (int i = 1; i <= 100; i++) {", at_mm=(40, 110))

    assert ink(long) > 10 * ink(short) > 0


def test_long_straight_lines_dont_count_short_ones_do() -> None:
    ruled, dash = paper(), paper()
    for y_mm in (110, 120, 130, 140):  # ruled lines across the box
        y = round(y_mm * MM)
        ImageDraw.Draw(im=ruled).line(xy=(round(25 * MM), y, round(185 * MM), y), fill=30, width=2)
    y = round(120 * MM)
    ImageDraw.Draw(im=dash).line(xy=(round(50 * MM), y, round(55 * MM), y), fill=30, width=4)

    assert ink(ruled) == pytest.approx(0.0, abs=0.05)
    assert ink(dash) >= BLANK_INK  # a 5 mm stroke: a minus, a dash


def test_printed_text_in_the_region_is_ink_so_its_answer_is_never_blank() -> None:
    page: Image.Image = with_box(paper())
    write(page, "Schreiben Sie eine Methode istVolljaehrig(int alter).", at_mm=(25, 95), size_mm=4)

    assert ink(page) > 20 * BLANK_INK


def test_a_masked_name_doesnt_count_nor_does_anything_outside_the_region() -> None:
    page: Image.Image = with_box(paper())
    write(page, "Lea Schneider", at_mm=(30, 100))
    write(page, "Notiz am Rand", at_mm=(30, 200))  # below the region
    name = Rect(x=30 / 210, y=100 / 297, width=60 / 210, height=8 / 297)

    assert ink(page) >= BLANK_INK
    assert ink(page, masks=(name,)) == pytest.approx(0.0, abs=0.05)


def test_a_coloured_pen_on_a_colour_scan_is_ink() -> None:
    page: Image.Image = with_box(paper()).convert(mode="RGB")
    font = ImageFont.truetype(font=str(FONTS_DIR / "ComicNeue-Regular.otf"), size=round(5 * MM))
    ImageDraw.Draw(im=page).text(
        xy=(round(40 * MM), round(110 * MM)), text="5050", fill=(200, 30, 30), font=font
    )

    assert ink(page) >= BLANK_INK
