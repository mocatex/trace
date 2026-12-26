"""Cutting what's written inside the name box's printed frame, for the name reader."""

import numpy as np
import pytest
from PIL import Image, ImageDraw

from trace_app.ingestion.name_box import frame, inside_frame

DPI = 200
MM: float = DPI / 25.4
MARGIN: int = round(2 * MM)


def px(mm: float) -> int:
    return round(mm * MM)


def box(width: float = 70, height: float = 20) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """A name box `width` by `height` mm as drawn, plus the margin the cut adds."""
    picture = Image.new(mode="L", size=(px(width) + 2 * MARGIN, px(height) + 2 * MARGIN), color=235)
    return picture, ImageDraw.Draw(picture)


def rule(draw: ImageDraw.ImageDraw, x0: float, y: float, x1: float) -> None:
    draw.line([(px(x0), px(y)), (px(x1), px(y))], fill=40, width=px(0.3))


def stroke(draw: ImageDraw.ImageDraw, x: float, y0: float, y1: float) -> None:
    draw.line([(px(x), px(y0)), (px(x), px(y1))], fill=60, width=px(0.5))


def framed(draw: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float) -> None:
    rule(draw, x0, y0, x1)
    rule(draw, x0, y1, x1)
    stroke(draw, x0, y0, y1)
    stroke(draw, x1, y0, y1)


def writing(draw: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float) -> None:
    """Short slanted strokes, like handwriting: never a long straight line."""
    x = x0
    while x < x1 - 2:
        draw.line([(px(x), px(y1)), (px(x + 1.5), px(y0))], fill=50, width=px(0.4))
        x += 3


def ink(picture: Image.Image) -> np.ndarray:
    return np.asarray(picture) < 150


def test_the_cut_is_the_inside_of_the_frame_without_its_lines_or_the_label_above() -> None:
    picture, draw = box()
    writing(draw, 3, 1, 30, 4)  # a printed label "Name" above the frame
    framed(draw, 3, 7, 70, 20)
    writing(draw, 8, 10, 50, 17)
    top, bottom, left, right = frame(ink(picture), DPI, MARGIN)
    assert top == pytest.approx(px(7), abs=px(1))
    assert bottom == pytest.approx(px(20), abs=px(1))
    assert left == pytest.approx(px(3), abs=px(1))
    assert right == pytest.approx(px(70), abs=px(1))
    inside = ink(inside_frame(picture, DPI, MARGIN))
    edges = np.concatenate([inside[:3].ravel(), inside[-3:].ravel(), inside[:, :3].ravel()])
    assert not edges.any()  # no frame line left
    assert inside.sum() > 1000  # the writing is all still there


def test_a_neighbours_frame_reaching_into_the_margin_is_left_out() -> None:
    picture, draw = box(height=16)
    framed(draw, 3, -6, 70, 1)  # the class field's frame, just above
    framed(draw, 3, 4, 70, 17)
    writing(draw, 8, 7, 50, 14)
    top, bottom, _, _ = frame(ink(picture), DPI, MARGIN)
    assert top == pytest.approx(px(4), abs=px(1))
    assert bottom == pytest.approx(px(17), abs=px(1))


def test_a_tall_straight_stroke_of_the_writing_is_no_side_and_stays() -> None:
    picture, draw = box()
    framed(draw, 3, 4, 70, 18)
    stroke(draw, 12, 5.5, 16.5)  # the H of "Huber", nearly as tall as the frame
    writing(draw, 14, 8, 50, 16)
    _, _, left, right = frame(ink(picture), DPI, MARGIN)
    assert left == pytest.approx(px(3), abs=px(1))
    assert right == pytest.approx(px(70), abs=px(1))
    inside = ink(inside_frame(picture, DPI, MARGIN))
    column: int = px(12) - left
    assert inside[:, column - 2 : column + 3].any(axis=1).sum() > px(8)


def test_a_crooked_scan_is_straightened_first() -> None:
    picture, draw = box()
    framed(draw, 3, 4, 70, 18)
    writing(draw, 8, 7, 50, 15)
    crooked = picture.rotate(1.5, resample=Image.Resampling.BICUBIC, fillcolor=235)
    inside = ink(inside_frame(crooked, DPI, MARGIN))
    assert inside.shape[0] == pytest.approx(px(14), abs=px(1.5))
    rows = inside.any(axis=1)
    assert not rows[:3].any()
    assert not rows[-3:].any()


def test_a_single_line_low_in_the_box_is_a_name_field_read_above() -> None:
    picture, draw = box()
    writing(draw, 5, 6, 50, 14)
    rule(draw, 3, 15, 70)
    top, bottom, _, _ = frame(ink(picture), DPI, MARGIN)
    assert bottom == pytest.approx(px(15), abs=px(1))
    assert top <= px(6)


def test_without_any_line_all_of_it_is_read() -> None:
    picture, draw = box()
    writing(draw, 5, 6, 50, 14)
    dark = ink(picture)
    assert frame(dark, DPI, MARGIN) == (0, dark.shape[0], 0, dark.shape[1])
    assert inside_frame(picture, DPI, MARGIN).size == picture.size


def test_an_empty_picture_stays_empty() -> None:
    assert inside_frame(Image.new(mode="RGB", size=(0, 0)), DPI, MARGIN).size == (0, 0)
