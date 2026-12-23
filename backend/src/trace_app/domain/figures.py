"""Figures: pictures an exercise's texts show (diagrams, ERDs, charts; spec §4.1).

A text places a figure by its name: `![ER diagram](figure:erd)`. Names are lowercase
letters, digits, `-` and `_`, unique within the exercise. Only PNG, JPEG and WebP: the
formats the AI reads.
"""

import re
import unicodedata
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Literal

from PIL import Image, UnidentifiedImageError

NAME_MAX_LENGTH: int = 40
NAME_PATTERN: re.Pattern[str] = re.compile(pattern=r"[a-z0-9][a-z0-9_-]*")
FALLBACK_NAME: str = "fig"
"""For pasted pictures and file names with nothing usable in them: fig-1, fig-2, …"""

MAX_BYTES: int = 10 * 1024 * 1024
MAX_SIDE: int = 8000
"""Pixels; the AI refuses larger pictures."""

type MediaType = Literal["image/png", "image/jpeg", "image/webp"]

_FORMATS: dict[str, tuple[MediaType, str]] = {
    "PNG": ("image/png", "png"),
    "JPEG": ("image/jpeg", "jpg"),
    "WEBP": ("image/webp", "webp"),
}
EXTENSIONS: frozenset[str] = frozenset(extension for _, extension in _FORMATS.values())
EXTENSION_OF: dict[str, str] = dict(_FORMATS.values())
"""File extension by media type: "image/jpeg" -> "jpg"."""

_UMLAUTS: dict[str, str] = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}


# ---- Names -------------------------------------------------------------------------------


def clean_name(name: str) -> str:
    """As stored: trimmed and lowercase ("ERD" -> "erd")."""
    return name.strip().lower()


def valid_name(name: str) -> bool:
    return len(name) <= NAME_MAX_LENGTH and NAME_PATTERN.fullmatch(string=name) is not None


def name_from_file(file_name: str) -> str:
    """A name from an uploaded file's name: "ERD Bibliothek.png" -> "erd-bibliothek"."""
    stem: str = file_name.rsplit(sep=".", maxsplit=1)[0] if "." in file_name else file_name
    text: str = "".join(_UMLAUTS.get(c, c) for c in stem.lower())
    ascii_text: str = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug: str = re.sub(pattern=r"[^a-z0-9_]+", repl="-", string=ascii_text).strip("-_")
    return slug[:NAME_MAX_LENGTH].rstrip("-_") or FALLBACK_NAME


def free_name(wanted: str, taken: Collection[str]) -> str:
    """`wanted` if no other figure of the exercise has it, else the first free `wanted-2`,
    `wanted-3`, …; a pasted picture ("fig") starts at fig-1."""
    if wanted != FALLBACK_NAME and wanted not in taken:
        return wanted
    number: int = 1 if wanted == FALLBACK_NAME else 2
    while True:
        suffix: str = f"-{number}"
        candidate: str = wanted[: NAME_MAX_LENGTH - len(suffix)] + suffix
        if candidate not in taken:
            return candidate
        number += 1


def rename_references(text: str, old: str, new: str) -> str:
    """The text with every `figure:old` (any case) changed to `figure:new`."""
    return re.sub(
        pattern=rf"(?<=[(<\s])figure:{re.escape(old)}(?=[\s)>])",
        repl=f"figure:{new}",
        string=text,
        flags=re.IGNORECASE,
    )


def task_with_unplaced(task: str, unplaced: Sequence[str]) -> str:
    """The task with the figures that no text places at its end, so none is left out."""
    if not unplaced:
        return task
    return "\n\n".join([task.rstrip(), *(f"![](figure:{name})" for name in unplaced)]).lstrip()


# ---- Pictures ----------------------------------------------------------------------------


class ImageRejectedError(ValueError):
    """`code`: why, for the UI, e.g. "figure_format_not_supported"."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code: str = code


@dataclass(frozen=True)
class ImageInfo:
    media_type: MediaType
    extension: str
    width: int
    """Pixels."""
    height: int
    pixel_ratio: int
    """2 for a Retina screenshot (144 dpi): shown at half its pixel size, as it was on screen."""


def inspect_image(data: bytes) -> ImageInfo:
    """What the picture is, or ImageRejectedError if TRACE can't use it."""
    if len(data) > MAX_BYTES:
        raise ImageRejectedError(code="figure_too_large", message="larger than 10 MB")
    try:
        with Image.open(fp=BytesIO(initial_bytes=data)) as image:
            image.verify()  # a broken or cut-off file fails here
        with Image.open(fp=BytesIO(initial_bytes=data)) as image:  # verify() used it up
            return _info(image)
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise ImageRejectedError(code="figure_unreadable", message=str(error)) from error


def _info(image: Image.Image) -> ImageInfo:
    known: tuple[MediaType, str] | None = _FORMATS.get(image.format or "")
    if known is None:
        raise ImageRejectedError(
            code="figure_format_not_supported", message=f"format {image.format}"
        )
    if getattr(image, "n_frames", 1) > 1:
        raise ImageRejectedError(code="figure_format_not_supported", message="animated")
    width, height = image.size
    if max(width, height) > MAX_SIDE:
        raise ImageRejectedError(code="figure_too_large", message=f"{width} x {height} pixels")
    media_type, extension = known
    return ImageInfo(
        media_type=media_type,
        extension=extension,
        width=width,
        height=height,
        pixel_ratio=_pixel_ratio(dpi=image.info.get("dpi")),
    )


def _pixel_ratio(dpi: object) -> int:
    """macOS saves Retina screenshots with 144 dpi; everything else is shown 1:1."""
    if isinstance(dpi, tuple) and dpi and isinstance(dpi[0], int | float) and 140 <= dpi[0] <= 150:
        return 2
    return 1
