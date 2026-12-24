"""Cutting answers out of page images, as the AI and its preview get them.

Nothing is stored: a crop is cut again whenever it's shown or sent, so it always matches
the current regions. Opening a page and cutting take about 25 ms; a small WebP for a grid
about 10 ms more, a full-size PNG for the AI about 0.1 s (measured on a 200 dpi A4 page).
"""

from collections.abc import Sequence
from typing import Final

from PIL import Image, ImageDraw

from trace_app.domain.regions import Box, Rect, margin_pixels, pixel_box
from trace_app.ingestion.pdf import RENDER_DPI

MARGIN: Final[int] = margin_pixels(dpi=RENDER_DPI)
"""The margin around every region, in pixels of a rendered page."""
MASK_FILL: Final[str] = "black"
"""Masked parts are solid black: clearly hidden, never mistaken for an empty answer."""

_TURNS: Final[dict[int, Image.Transpose]] = {
    90: Image.Transpose.ROTATE_270,  # PIL turns counter-clockwise; rotation is clockwise
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_90,
}


def upright(image: Image.Image, rotation: int) -> Image.Image:
    """The page as shown: turned clockwise by `rotation` degrees (0, 90, 180, 270), without
    any loss."""
    turn: Image.Transpose | None = _TURNS.get(rotation)
    return image.transpose(method=turn) if turn is not None else image


def cut(
    page: Image.Image, area: Rect, masks: Sequence[Rect] = (), margin: int = MARGIN
) -> Image.Image:
    """The area of an upright page, grown by `margin`, with the masks on that page blacked
    out (each grown by the margin too, so a name that sits a little off stays hidden)."""
    box: Box = pixel_box(area, page.width, page.height, margin)
    crop: Image.Image = page.crop(box=(box.left, box.top, box.right, box.bottom))
    draw: ImageDraw.ImageDraw | None = None
    for mask in masks:
        hidden: Box | None = pixel_box(mask, page.width, page.height, margin).intersection(box)
        if hidden is None:
            continue
        draw = draw or ImageDraw.Draw(im=crop)
        inside: Box = hidden.moved(dx=-box.left, dy=-box.top)
        # PIL's rectangle includes its last pixel; the box's right and bottom are excluded.
        draw.rectangle(
            xy=(inside.left, inside.top, inside.right - 1, inside.bottom - 1), fill=MASK_FILL
        )
    return crop
