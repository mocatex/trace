"""Reading PDFs with PDFium (pypdfium2).

PDFium may only be used by one thread at a time, so every call goes through one lock; the
slower work afterwards (encoding the images) runs in parallel.
"""

import threading
from pathlib import Path
from typing import BinaryIO

import pypdfium2 as pdfium
from PIL import Image

RENDER_DPI: int = 200
"""Enough for handwriting and for the AI; scans usually have 150-300 dpi."""
_POINTS_PER_INCH: int = 72
_LOCK = threading.Lock()


class PdfUnreadableError(Exception):
    """Not a PDF, damaged, or protected by a password."""


def count_pages(source: Path | BinaryIO) -> int:
    """How many pages; PdfUnreadableError if PDFium can't open it. A file object is left
    open."""
    with _LOCK:
        try:
            pdf = pdfium.PdfDocument(source)
        except pdfium.PdfiumError as error:
            raise PdfUnreadableError(str(error)) from error
        try:
            return len(pdf)
        finally:
            pdf.close()


def render_page(path: Path, index: int, dpi: int = RENDER_DPI) -> Image.Image:
    """Page `index` (from 0) at `dpi`, in colour."""
    with _LOCK:
        pdf = pdfium.PdfDocument(path)
        try:
            image: object = pdf[index].render(scale=dpi / _POINTS_PER_INCH).to_pil()
        finally:
            pdf.close()
    assert isinstance(image, Image.Image)
    return image


def page_texts(path: Path) -> list[str]:
    """The PDF's own text of each page (empty for a scanned page): exact wording and code for
    the AI import. Hyphens PDFium marks as line-break hyphens are taken out ("da-nach" ->
    "danach")."""
    with _LOCK:
        pdf = pdfium.PdfDocument(path)
        try:
            texts: list[str] = [str(page.get_textpage().get_text_range()) for page in pdf]
        finally:
            pdf.close()
    return [text.replace("\ufffe", "").replace("\r\n", "\n").strip() for text in texts]
