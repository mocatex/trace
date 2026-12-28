"""Blank exam material for the AI import (spec §4.1): what the AI gets, and figures cut out.

PDFs and screenshots are the main input: every page goes to the AI as a picture, a PDF's page
also with its own text (exact wording and code). LaTeX, Markdown and text files go as text.
Word files go as their text, with their embedded pictures marked where they stand ([picture
3]) and sent as pictures; they are read with the standard library (a .docx is a ZIP of XML).
Only blank material belongs here: no student data.
"""

import re
import zipfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Final, Literal
from xml.etree import ElementTree

import numpy as np
from PIL import Image, ImageOps

from trace_app.domain.figures import ImageRejectedError, inspect_image
from trace_app.domain.json import JSONObject
from trace_app.ingestion import pdf
from trace_app.ingestion.pdf import PdfUnreadableError

FileKind = Literal["pdf", "image", "text", "docx"]

KIND_OF: Final[dict[str, FileKind]] = {
    "pdf": "pdf",
    "png": "image",
    "jpg": "image",
    "jpeg": "image",
    "webp": "image",
    "tex": "text",
    "md": "text",
    "txt": "text",
    "docx": "docx",
}
"""By file extension, lowercase."""

MAX_FILES: Final[int] = 10
MAX_FILE_BYTES: Final[int] = 30 * 1024 * 1024
MAX_PAGES: Final[int] = 30
"""Pages over all files: each goes to the AI as a picture."""
MAX_PICTURES: Final[int] = 30
"""Pictures embedded in Word files."""
MAX_TEXT_CHARACTERS: Final[int] = 200_000
"""Per text file or Word file: far more than any exam."""
MAX_UNPACKED_BYTES: Final[int] = 100 * 1024 * 1024
"""What a Word file may unpack to (against ZIP bombs)."""

AI_DPI: Final[int] = 150
"""Pages as the AI reads them: sharp enough for small print, about 1240 x 1750 pixels."""
FIGURE_DPI: Final[int] = 200
"""Figures cut from a PDF page. Shown at half their pixel size (like a Retina screenshot),
so about as large as printed."""
FIGURE_MARGIN: Final[float] = 0.015
"""Added around the AI's rough area on every side (share of the page's width and height)
before the white margins are trimmed."""
_INK: Final[int] = 235
"""Grey values below this count as printed (0 black, 255 white)."""
_TRIM_PADDING: Final[int] = 8
"""Pixels of white kept around a trimmed figure."""
_GAP: Final[int] = 12
"""Pixels of white (at 200 dpi, about 1.5 mm; more than the trim padding) that separate what
the edge cuts through from the figure."""


class MaterialError(Exception):
    """A file the import can't use. `code` as in the API's errors."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code: str = code


@dataclass(frozen=True)
class MaterialFile:
    path: Path
    name: str
    """As uploaded, e.g. "Test 1.pdf"."""
    kind: FileKind


@dataclass(frozen=True)
class MaterialPage:
    """One page as the AI sees it: a page of a PDF or a screenshot."""

    file: int
    """Its file's place in the import, from 0."""
    index: int
    """The page within its file, from 0 (always 0 for a screenshot)."""
    text: str = ""
    """The PDF's own text of the page; empty for a screenshot or a scanned page."""


@dataclass(frozen=True)
class Picture:
    """A picture embedded in a Word file, numbered over the whole import from 1."""

    number: int
    data: bytes
    media_type: str


@dataclass(frozen=True)
class Source:
    """A text file, or a Word file's text (its pictures marked as [picture 3])."""

    name: str
    text: str


@dataclass(frozen=True)
class WordText:
    """A Word file as the AI gets it."""

    text: str
    """Its pictures marked where they stand: [picture 3], or [picture 4: not readable]."""
    pictures: list[Picture]
    """The pictures that are sent; numbers of those marked "not readable" or "not included"
    are missing."""
    next_picture: int
    """The number the next Word file's first picture gets: every picture marked in the text
    has its own number, sent or not."""


@dataclass(frozen=True)
class Material:
    pages: list[MaterialPage] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    pictures: list[Picture] = field(default_factory=list)

    @property
    def picture_numbers(self) -> frozenset[int]:
        """The numbers of the Word pictures sent (not 1 to n: unreadable ones are left out)."""
        return frozenset(picture.number for picture in self.pictures)


def file_kind(name: str) -> FileKind:
    extension: str = name.rsplit(sep=".", maxsplit=1)[-1].lower() if "." in name else ""
    kind: FileKind | None = KIND_OF.get(extension)
    if kind is None:
        raise MaterialError(
            code="import_file_kind",
            message=f"{name}: only PDF, PNG, JPEG, WebP, .tex, .md, .txt and .docx files",
        )
    return kind


def extension_of(name: str) -> str:
    """The file's extension as stored ("JPEG" -> "jpeg"); `file_kind` has accepted it."""
    return name.rsplit(sep=".", maxsplit=1)[-1].lower()


def check_file(file: MaterialFile) -> int:
    """How many pages it adds (0 for a text or Word file); MaterialError if it can't be read.
    Word files are read whole here, so a broken one is refused at the upload."""
    try:
        match file.kind:
            case "pdf":
                return pdf.count_pages(file.path)
            case "image":
                inspect_image(file.path.read_bytes())
                return 1
            case "text":
                _read_text(file)
                return 0
            case "docx":
                read_docx(file, first_picture=1)
                return 0
    except (PdfUnreadableError, ImageRejectedError) as error:
        raise MaterialError(
            code="import_file_unreadable", message=f"{file.name}: {error}"
        ) from error


def read_material(files: Sequence[MaterialFile]) -> Material:
    """Everything the AI gets, in upload order. The files were checked at the upload."""
    material = Material()
    next_picture: int = 1
    for number, file in enumerate(files):
        match file.kind:
            case "pdf":
                for index, text in enumerate(pdf.page_texts(file.path)):
                    material.pages.append(MaterialPage(file=number, index=index, text=text))
            case "image":
                material.pages.append(MaterialPage(file=number, index=0))
            case "text":
                material.sources.append(Source(name=file.name, text=_read_text(file)))
            case "docx":
                word: WordText = read_docx(
                    file, first_picture=next_picture, room=MAX_PICTURES - len(material.pictures)
                )
                material.sources.append(Source(name=file.name, text=word.text))
                material.pictures.extend(word.pictures)
                next_picture = word.next_picture
    return material


def material_pages(files: Sequence[MaterialFile]) -> list[MaterialPage]:
    """The pages as `read_material` numbers them, without their text and without reading the
    text and Word files: for what needs only a page's picture (pass 2, cutting a figure again)."""
    pages: list[MaterialPage] = []
    for number, file in enumerate(files):
        match file.kind:
            case "pdf":
                count: int = pdf.count_pages(file.path)
                pages.extend(MaterialPage(file=number, index=index) for index in range(count))
            case "image":
                pages.append(MaterialPage(file=number, index=0))
            case "text" | "docx":
                pass
    return pages


def page_picture(file: MaterialFile, index: int, dpi: int) -> Image.Image:
    """A page in colour: a PDF page rendered at `dpi`, a screenshot as it is (turned upright by
    its EXIF orientation, as a phone photo needs)."""
    if file.kind == "pdf":
        return pdf.render_page(file.path, index, dpi=dpi)
    with Image.open(file.path) as image:
        return ImageOps.exif_transpose(image).convert(mode="RGB")


def png(image: Image.Image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


# ---- Figures ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Box:
    """An area of a page, as shares of its width and height (0 top left, 1 bottom right)."""

    left: float
    top: float
    right: float
    bottom: float

    def valid(self) -> bool:
        return 0 <= self.left < self.right <= 1 and 0 <= self.top < self.bottom <= 1


def box_json(box: Box) -> JSONObject:
    """As stored with a figure (rounded to a hundredth of a percent)."""
    return {
        "left": round(box.left, 4),
        "top": round(box.top, 4),
        "right": round(box.right, 4),
        "bottom": round(box.bottom, 4),
    }


def box_of(value: JSONObject) -> Box:
    return Box(
        float(str(value["left"])),
        float(str(value["top"])),
        float(str(value["right"])),
        float(str(value["bottom"])),
    )


def cut_figure(page: Image.Image, box: Box) -> Image.Image:
    """The figure in the AI's area (see `figure_area`)."""
    return cut_area(page, figure_area(page, box))


def cut_area(page: Image.Image, box: Box) -> Image.Image:
    return page.crop(_pixels(page, box))


def figure_area(page: Image.Image, box: Box) -> Box:
    """What `cut_figure` cuts: the area, a little larger than the AI said (its area is rough),
    with the white margins trimmed. What the area's edge cuts through is left out when white
    separates it from the figure: half a line of the text above, a line running out at the
    sides, the border of an answer box below. A blank area stays as it is."""
    widened = Box(
        max(0.0, box.left - FIGURE_MARGIN),
        max(0.0, box.top - FIGURE_MARGIN),
        min(1.0, box.right + FIGURE_MARGIN),
        min(1.0, box.bottom + FIGURE_MARGIN),
    )
    return _trimmed(page, widened, drop_edges=True)


def drawn_area(page: Image.Image, box: Box) -> Box:
    """The area as the teacher drew it, only its white margins trimmed."""
    return _trimmed(page, box, drop_edges=False)


def _pixels(page: Image.Image, box: Box) -> tuple[int, int, int, int]:
    width, height = page.size
    return (
        max(0, round(box.left * width)),
        max(0, round(box.top * height)),
        min(width, max(round(box.left * width) + 1, round(box.right * width))),
        min(height, max(round(box.top * height) + 1, round(box.bottom * height))),
    )


def _trimmed(page: Image.Image, box: Box, drop_edges: bool) -> Box:
    """The part of `box` with ink, plus a little white around it, never past `box`."""
    x0, y0, x1, y1 = _pixels(page, box)
    ink: np.ndarray = np.asarray(page.crop((x0, y0, x1, y1)).convert(mode="L")) < _INK
    if not ink.any():
        return box
    last_row, last_column = ink.shape[0] - 1, ink.shape[1] - 1
    rows: list[_Band] = _bands(ink.any(axis=1))
    if drop_edges:
        rows = _kept(
            rows,
            last=last_row,
            at_side=lambda band: bool(ink[band[0] : band[1] + 1, [0, -1]].any()),
        )
    top, bottom = rows[0][0], rows[-1][1] + 1
    columns: list[_Band] = _bands(ink[top:bottom].any(axis=0))
    if drop_edges:
        columns = _kept(columns, last=last_column, at_side=lambda _: False)
    left, right = columns[0][0], columns[-1][1] + 1
    width, height = page.size
    return Box(
        (x0 + max(0, left - _TRIM_PADDING)) / width,
        (y0 + max(0, top - _TRIM_PADDING)) / height,
        (x0 + min(x1 - x0, right + _TRIM_PADDING)) / width,
        (y0 + min(y1 - y0, bottom + _TRIM_PADDING)) / height,
    )


type _Band = tuple[int, int]
"""First and last row (or column) of ink with no gap of white between."""


def _bands(used: np.ndarray) -> list[_Band]:
    marked: list[int] = [int(i) for i in np.flatnonzero(used)]
    bands: list[list[int]] = [[marked[0], marked[0]]]
    for index in marked[1:]:
        if index - bands[-1][1] > _GAP:
            bands.append([index, index])
        else:
            bands[-1][1] = index
    return [(first, last) for first, last in bands]


def _kept(bands: list[_Band], last: int, at_side: Callable[[_Band], bool]) -> list[_Band]:
    """Without the bands at either end that are cut off: touching the cut's edge there (or its
    sides, for rows) and thin, less than a third of what is left."""

    def cut_off(band: _Band, edge: bool, rest: list[_Band]) -> bool:
        span: int = rest[-1][1] - rest[0][0] + 1
        return (edge or at_side(band)) and band[1] - band[0] + 1 < span / 3

    kept: list[_Band] = list(bands)
    while len(kept) > 1:
        if cut_off(kept[0], edge=kept[0][0] == 0, rest=kept[1:]):
            kept = kept[1:]
        elif cut_off(kept[-1], edge=kept[-1][1] == last, rest=kept[:-1]):
            kept = kept[:-1]
        else:
            break
    return kept


# ---- Text and Word files --------------------------------------------------------------------


def _read_text(file: MaterialFile) -> str:
    data: bytes = file.path.read_bytes()
    try:
        text: str = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")  # older Windows editors
    if len(text) > MAX_TEXT_CHARACTERS:
        raise MaterialError(
            code="import_file_too_large", message=f"{file.name}: more than 200,000 characters"
        )
    return text.replace("\r\n", "\n")


_W: Final[str] = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A: Final[str] = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_R: Final[str] = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_V: Final[str] = "{urn:schemas-microsoft-com:vml}"
_RELATIONSHIP: Final[str] = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_PICTURE_FORMATS: Final[dict[str, str]] = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
}


def read_docx(file: MaterialFile, first_picture: int, room: int = MAX_PICTURES) -> WordText:
    """The Word file's text, paragraph by paragraph (table rows as "cell | cell"), and up to
    `room` of its pictures in the order they stand, numbered from `first_picture`. A picture
    TRACE can't read (e.g. a Windows drawing) or has no room for is marked as such in the
    text."""
    try:
        with zipfile.ZipFile(file.path) as archive:
            unpacked: int = sum(info.file_size for info in archive.infolist())
            if unpacked > MAX_UNPACKED_BYTES:
                raise MaterialError(
                    code="import_file_too_large", message=f"{file.name}: unpacks to over 100 MB"
                )
            targets: dict[str, str] = _relationships(archive)
            body: ElementTree.Element = ElementTree.fromstring(archive.read("word/document.xml"))
            reader = _DocxReader(archive, targets, first_picture, room)
            lines: list[str] = reader.lines(body)
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as error:
        raise MaterialError(
            code="import_file_unreadable", message=f"{file.name}: not a readable Word file"
        ) from error
    text: str = re.sub(pattern=r"\n{3,}", repl="\n\n", string="\n".join(lines)).strip()
    if len(text) > MAX_TEXT_CHARACTERS:
        raise MaterialError(
            code="import_file_too_large", message=f"{file.name}: more than 200,000 characters"
        )
    return WordText(text=text, pictures=reader.pictures, next_picture=reader.next_picture)


def _relationships(archive: zipfile.ZipFile) -> dict[str, str]:
    """Picture ids to their file in the archive ("rId7" -> "word/media/image1.png")."""
    try:
        root: ElementTree.Element = ElementTree.fromstring(
            archive.read("word/_rels/document.xml.rels")
        )
    except KeyError:
        return {}
    targets: dict[str, str] = {}
    for relationship in root.iter(f"{_RELATIONSHIP}Relationship"):
        target: str = relationship.get("Target", "")
        if relationship.get("TargetMode") == "External" or not target:
            continue
        targets[relationship.get("Id", "")] = (
            target.lstrip("/") if target.startswith("/") else f"word/{target}"
        )
    return targets


class _DocxReader:
    def __init__(
        self, archive: zipfile.ZipFile, targets: dict[str, str], first_picture: int, room: int
    ) -> None:
        self._archive: zipfile.ZipFile = archive
        self._targets: dict[str, str] = targets
        self.next_picture: int = first_picture
        self._room: int = room
        self.pictures: list[Picture] = []

    def lines(self, root: ElementTree.Element) -> list[str]:
        body: ElementTree.Element | None = root.find(f"{_W}body")
        if body is None:
            return []
        lines: list[str] = []
        for element in body:
            if element.tag == f"{_W}p":
                lines.append(self._paragraph(element))
            elif element.tag == f"{_W}tbl":
                lines.extend(self._table(element))
        return lines

    def _table(self, table: ElementTree.Element) -> list[str]:
        rows: list[str] = []
        for row in table.iter(f"{_W}tr"):
            cells: list[str] = [
                " ".join(self._paragraph(paragraph) for paragraph in cell.iter(f"{_W}p")).strip()
                for cell in row.iter(f"{_W}tc")
            ]
            rows.append(" | ".join(cells))
        return ["", *rows, ""]

    def _paragraph(self, paragraph: ElementTree.Element) -> str:
        """Its text in order: text runs, tabs, line breaks, and pictures as [picture N]."""
        parts: list[str] = []
        for element in paragraph.iter():
            tag: str = element.tag
            if tag == f"{_W}t":
                parts.append(element.text or "")
            elif tag == f"{_W}tab":
                parts.append("\t")
            elif tag in {f"{_W}br", f"{_W}cr"}:
                parts.append("\n")
            elif tag == f"{_A}blip":
                parts.append(self._picture(element.get(f"{_R}embed", "")))
            elif tag == f"{_V}imagedata":
                parts.append(self._picture(element.get(f"{_R}id", "")))
        return "".join(parts)

    def _picture(self, reference: str) -> str:
        number: int = self.next_picture
        self.next_picture += 1
        target: str | None = self._targets.get(reference)
        if target is None or len(self.pictures) >= self._room:
            return f"[picture {number}: not included]"
        try:
            data: bytes = self._archive.read(target)
            with Image.open(BytesIO(data)) as image:
                media_type: str | None = _PICTURE_FORMATS.get(image.format or "")
                if media_type is None:  # e.g. GIF, BMP, TIFF: sent as PNG
                    data, media_type = png(image.convert(mode="RGB")), "image/png"
        except KeyError, OSError, Image.DecompressionBombError:  # not a picture: OSError
            return f"[picture {number}: not readable]"  # e.g. EMF/WMF drawings
        self.pictures.append(Picture(number=number, data=data, media_type=media_type))
        return f"[picture {number}]"
