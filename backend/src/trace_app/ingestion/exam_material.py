"""Blank exam material for the AI import (spec §4.1): what the AI gets, and figures cut out.

PDFs and screenshots are the main input: every page goes to the AI as a picture, a PDF's page
also with its own text (exact wording and code). LaTeX, Markdown and text files go as text.
Word files go as their text, with their embedded pictures marked where they stand ([picture
3]) and sent as pictures; they are read with the standard library (a .docx is a ZIP of XML).
Only blank material belongs here: no student data.
"""

import re
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Final, Literal
from xml.etree import ElementTree

from PIL import Image, ImageOps, UnidentifiedImageError

from trace_app.domain.figures import ImageRejectedError, inspect_image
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
class Material:
    pages: list[MaterialPage] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    pictures: list[Picture] = field(default_factory=list)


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
                text, pictures = read_docx(
                    file,
                    first_picture=len(material.pictures) + 1,
                    room=MAX_PICTURES - len(material.pictures),
                )
                material.sources.append(Source(name=file.name, text=text))
                material.pictures.extend(pictures)
    return material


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


def cut_figure(page: Image.Image, box: Box) -> Image.Image:
    """The area, a little larger than the AI said (its area is rough), with the white margins
    trimmed. A blank area stays as cut."""
    width, height = page.size
    area: tuple[int, int, int, int] = (
        max(0, round((box.left - FIGURE_MARGIN) * width)),
        max(0, round((box.top - FIGURE_MARGIN) * height)),
        min(width, round((box.right + FIGURE_MARGIN) * width)),
        min(height, round((box.bottom + FIGURE_MARGIN) * height)),
    )
    cut: Image.Image = page.crop(area)
    ink: Image.Image = cut.convert(mode="L").point(lambda grey: 255 if grey < _INK else 0)
    found: tuple[int, int, int, int] | None = ink.getbbox()
    if found is None:
        return cut
    left, top, right, bottom = found
    return cut.crop(
        (
            max(0, left - _TRIM_PADDING),
            max(0, top - _TRIM_PADDING),
            min(cut.width, right + _TRIM_PADDING),
            min(cut.height, bottom + _TRIM_PADDING),
        )
    )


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


def read_docx(
    file: MaterialFile, first_picture: int, room: int = MAX_PICTURES
) -> tuple[str, list[Picture]]:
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
    return text, reader.pictures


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
        self._next: int = first_picture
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
        parts: list[str] = []
        for element in paragraph.iter():
            match element.tag:
                case tag if tag == f"{_W}t":
                    parts.append(element.text or "")
                case tag if tag == f"{_W}tab":
                    parts.append("\t")
                case tag if tag in {f"{_W}br", f"{_W}cr"}:
                    parts.append("\n")
                case tag if tag == f"{_A}blip":
                    parts.append(self._picture(element.get(f"{_R}embed", "")))
                case tag if tag == f"{_V}imagedata":
                    parts.append(self._picture(element.get(f"{_R}id", "")))
                case _:
                    pass
        return "".join(parts)

    def _picture(self, reference: str) -> str:
        number: int = self._next
        self._next += 1
        target: str | None = self._targets.get(reference)
        if target is None or len(self.pictures) >= self._room:
            return f"[picture {number}: not included]"
        try:
            data: bytes = self._archive.read(target)
            with Image.open(BytesIO(data)) as image:
                media_type: str | None = _PICTURE_FORMATS.get(image.format or "")
                if media_type is None:  # e.g. GIF, BMP, TIFF: sent as PNG
                    data, media_type = png(image.convert(mode="RGB")), "image/png"
        except KeyError, UnidentifiedImageError, OSError, Image.DecompressionBombError:
            return f"[picture {number}: not readable]"  # e.g. EMF/WMF drawings
        self.pictures.append(Picture(number=number, data=data, media_type=media_type))
        return f"[picture {number}]"
