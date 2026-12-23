"""What TRACE keeps of a rendered page (ingestion/page_images.py)."""

import io

import numpy as np
from PIL import Image, ImageDraw

from trace_app.ingestion import page_images


def page(colour: str | None = None, text_lines: int = 20) -> Image.Image:
    """An A4-ish page at 50 dpi with some black lines of "text" (and a coloured box)."""
    image = Image.new(mode="RGB", size=(413, 585), color=(245, 245, 242))
    draw = ImageDraw.Draw(im=image)
    for line in range(text_lines):
        draw.rectangle(xy=(60, 80 + line * 20, 350, 84 + line * 20), fill=(20, 20, 20))
    if colour is not None:
        draw.rectangle(xy=(100, 500, 300, 540), fill=colour)
    return image


def opened(data: bytes) -> Image.Image:
    image: Image.Image = Image.open(fp=io.BytesIO(initial_bytes=data))
    image.load()
    return image


def colour_spread(data: bytes) -> int:
    """How far the colour channels lie apart at most (0: grey)."""
    pixels = np.asarray(opened(data).convert(mode="RGB"), dtype=np.int16)
    return int((pixels.max(axis=2) - pixels.min(axis=2)).max())


def test_a_grey_scan_is_kept_grey_and_a_coloured_one_in_colour() -> None:
    noisy: Image.Image = page()
    noisy.putpixel(xy=(200, 300), value=(250, 230, 245))  # a speck of scanner colour noise
    grey = page_images.prepare(noisy)
    coloured = page_images.prepare(page(colour="#d22"))

    assert colour_spread(grey.image) <= 2  # WebP stores colour; the page has none
    assert colour_spread(coloured.image) > 100
    assert (grey.width, grey.height) == (413, 585)


def test_the_thumbnail_is_small() -> None:
    thumbnail: Image.Image = opened(page_images.prepare(page()).thumbnail)

    assert thumbnail.width <= page_images.THUMBNAIL_SIZE[0]
    assert thumbnail.height <= page_images.THUMBNAIL_SIZE[1]


def test_a_page_without_ink_is_empty_one_handwritten_line_is_not() -> None:
    assert page_images.prepare(page(text_lines=0)).empty
    assert not page_images.prepare(page(text_lines=1)).empty
    assert not page_images.prepare(page()).empty


def test_marks_at_the_edge_dont_count_as_ink() -> None:
    image: Image.Image = page(text_lines=0)
    ImageDraw.Draw(im=image).rectangle(xy=(0, 0, 412, 15), fill=(0, 0, 0))  # scanner shadow

    assert page_images.prepare(image).empty
