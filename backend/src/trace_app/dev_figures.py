"""Made-up figures for the test data (dev_exams.py), drawn here, so no picture file has to be
in the repository."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

_INK: tuple[int, int, int, int] = (20, 20, 20, 255)
_BLUE: tuple[int, int, int, int] = (40, 110, 200, 255)


def array_werte() -> bytes:
    """The array `werte` as three boxes with their indexes. Like a Retina screenshot: twice
    the pixels, 144 dpi, and a transparent background (black lines on it must stay readable
    in dark mode)."""
    scale: int = 2
    image: Image.Image = Image.new(mode="RGBA", size=(360 * scale, 130 * scale), color=(0, 0, 0, 0))
    draw = ImageDraw.Draw(im=image)
    font = ImageFont.load_default(size=22 * scale)
    small = ImageFont.load_default(size=16 * scale)
    draw.text(xy=(10 * scale, 42 * scale), text="werte", font=font, fill=_INK)
    for index, value in enumerate((3, 7, 12)):
        left: int = (110 + index * 80) * scale
        draw.rectangle(
            xy=(left, 30 * scale, left + 80 * scale, 80 * scale), outline=_INK, width=2 * scale
        )
        draw.text(
            xy=(left + 40 * scale, 55 * scale), text=str(value), font=font, fill=_INK, anchor="mm"
        )
        draw.text(
            xy=(left + 40 * scale, 100 * scale),
            text=str(index),
            font=small,
            fill=_BLUE,
            anchor="mm",
        )
    return _png(image, dpi=144)


def bar_chart() -> bytes:
    """The values 3, 7 and 12 as bars, with their average as a dashed line."""
    image: Image.Image = Image.new(mode="RGB", size=(320, 200), color="white")
    draw = ImageDraw.Draw(im=image)
    font = ImageFont.load_default(size=14)
    base: int = 170
    for index, value in enumerate((3, 7, 12)):
        left: int = 60 + index * 80
        draw.rectangle(xy=(left, base - value * 12, left + 50, base), fill=_BLUE)
        draw.text(xy=(left + 25, base + 14), text=str(value), font=font, fill=_INK, anchor="mm")
    average: int = base - round(22 / 3 * 12)
    for x in range(40, 300, 12):
        draw.line(xy=(x, average, x + 6, average), fill=_INK, width=2)
    draw.text(xy=(44, average - 22), text="Durchschnitt", font=font, fill=_INK)
    return _png(image)


def _png(image: Image.Image, dpi: int | None = None) -> bytes:
    buffer = BytesIO()
    if dpi is None:
        image.save(fp=buffer, format="PNG")
    else:
        image.save(fp=buffer, format="PNG", dpi=(dpi, dpi))
    return buffer.getvalue()
