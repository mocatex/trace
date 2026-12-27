"""Builds the request of the exam import's pass 1 (spec §4.1) from its versioned prompt
(`prompts/`): the pages as pictures, each with the PDF's own text, then the source files, the
pictures of Word files and the instructions. Changing the prompt file or the way it's put
together needs a new `IMPORT_PROMPT_VERSION` (a new file), so every stored call says which
prompt it got."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from trace_app.domain.exam_import import problems_note
from trace_app.domain.exam_settings import Language
from trace_app.ingestion.exam_material import Picture, Source
from trace_app.llm.backend import AiRequest, Block, ImageBlock, TextBlock
from trace_app.llm.prompting import LANGUAGE_NAMES, prompt_parts
from trace_app.llm.schema import import_schema

IMPORT_PROMPT_VERSION: Final[str] = "exam_import_v1"
PURPOSE: Final[str] = "exam_import"


@dataclass(frozen=True)
class PageForImport:
    picture: bytes
    """PNG."""
    source: str
    """Where it comes from, e.g. 'From "Test 1.pdf", page 2.'"""
    text: str = ""
    """The PDF's own text of the page; empty for a screenshot or a scanned page."""


def import_request(
    pages: Sequence[PageForImport],
    sources: Sequence[Source],
    pictures: Sequence[Picture],
    language: Language,
    problems: Sequence[str] = (),
) -> AiRequest:
    """Pass 1 for the whole material; with the `problems` of a rejected first result, the
    second attempt."""
    parts = prompt_parts(IMPORT_PROMPT_VERSION)
    blocks: list[Block] = []
    for number, page in enumerate(pages, start=1):
        text: str = parts["page"].substitute(number=number, source=page.source)
        if page.text:
            text += "\n\n" + parts["page_text"].substitute(text=page.text)
        blocks += [TextBlock(text), ImageBlock(media_type="image/png", data=page.picture)]
    blocks += [
        TextBlock(parts["source"].substitute(name=source.name, text=source.text))
        for source in sources
    ]
    for picture in pictures:
        blocks += [
            TextBlock(parts["picture"].substitute(number=picture.number)),
            ImageBlock(media_type=picture.media_type, data=picture.data),
        ]
    blocks.append(TextBlock(parts["instructions"].substitute()))
    if problems:
        blocks.append(TextBlock(parts["retry"].substitute(problems=problems_note(problems))))
    return AiRequest(
        purpose=PURPOSE,
        prompt_version=IMPORT_PROMPT_VERSION,
        system=parts["system"].substitute(language=LANGUAGE_NAMES[language]),
        blocks=tuple(blocks),
        schema=import_schema(),
        attempt=2 if problems else 1,
        material={
            "pages": [page.text for page in pages],
            "sources": [source.text for source in sources],
        },
    )
