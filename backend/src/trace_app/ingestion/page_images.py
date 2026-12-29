"""What TRACE keeps of a rendered page, and what it measures on it."""

import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter

THUMBNAIL_SIZE: tuple[int, int] = (300, 425)
"""At most; about A4's proportions."""
EMPTY_INK: float = 0.0003
"""Below this share of dark pixels a page counts as empty: a page printed by the school has
far more (≥ 0.3 %), one handwritten line about 0.06 %."""
_INNER: float = 0.075
"""Ignored on every side for the ink: scanner shadows, punched holes."""
_DARK: int = 128
_COLOUR: int = 24
"""Pixels whose colour channels differ by more than this count as coloured."""
_SIGNATURE_SIZE: tuple[int, int] = (30, 42)
_SIGNATURE_BLUR: float = 1.5


@dataclass(frozen=True)
class RenderedPage:
    image: bytes
    """WebP."""
    thumbnail: bytes
    """WebP."""
    width: int
    height: int
    empty: bool


def prepare(image: Image.Image) -> RenderedPage:
    """The page as WebP files and whether it's empty. Grey unless the scan has real colour
    (e.g. a red pen): a scanner's colour noise would only take space."""
    if not _has_colour(image):
        image = image.convert(mode="L")
    thumbnail: Image.Image = image.copy()
    thumbnail.thumbnail(size=THUMBNAIL_SIZE)
    return RenderedPage(
        image=_webp(image, quality=90),
        thumbnail=_webp(thumbnail, quality=80),
        width=image.width,
        height=image.height,
        empty=ink_share(image) < EMPTY_INK,
    )


def ink_share(image: Image.Image) -> float:
    """The share of dark pixels, without the page's edges."""
    pixels = np.asarray(image.convert(mode="L"))
    height, width = pixels.shape
    top, left = int(height * _INNER), int(width * _INNER)
    inner = pixels[top : height - top, left : width - left]
    return float((inner < _DARK).mean())


def blank_signature() -> np.ndarray:
    """An empty page's: for a page whose picture is missing (deleted by hand)."""
    width, height = _SIGNATURE_SIZE
    return np.full((height, width), 255, dtype=np.float32)


def signature(thumbnail: bytes) -> np.ndarray:
    """A tiny, blurred version of the page (30 x 42 values) to compare pages by their layout:
    two copies of page 1 look alike, whatever is written on them."""
    with Image.open(fp=io.BytesIO(initial_bytes=thumbnail)) as image:
        small: Image.Image = (
            image.convert(mode="L")
            .filter(ImageFilter.GaussianBlur(radius=_SIGNATURE_BLUR))
            .resize(size=_SIGNATURE_SIZE, resample=Image.Resampling.BOX)
        )
    return np.asarray(small, dtype=np.float32)


def _has_colour(image: Image.Image) -> bool:
    if image.mode == "L":
        return False
    pixels = np.asarray(image.convert(mode="RGB").reduce(8), dtype=np.int16)
    spread = pixels.max(axis=2) - pixels.min(axis=2)
    return bool((spread > _COLOUR).mean() > 0.001)


def _webp(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    # method 2: half the time of the default (4) for the same size
    image.save(fp=buffer, format="WEBP", quality=quality, method=2)
    return buffer.getvalue()
