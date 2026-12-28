"""Builds the requests of the exam import (spec §4.1) from their versioned prompts
(`prompts/`). Pass 1, for the whole material: the pages as pictures, each with the PDF's own
text, then the source files, the pictures of Word files and the instructions. Pass 2, per
exercise: the exercise as read, its figures and the pictures of its pages. Changing a prompt
file or the way it's put together needs a new version (a new file), so every stored call says
which prompt it got."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from trace_app.domain.exam_import import problems_note
from trace_app.domain.exam_settings import Language
from trace_app.ingestion.exam_material import Picture, Source
from trace_app.llm.backend import AiRequest, Block, ImageBlock, TextBlock
from trace_app.llm.prompting import LANGUAGE_NAMES, prompt_parts
from trace_app.llm.schema import draft_schema, import_schema

IMPORT_PROMPT_VERSION: Final[str] = "exam_import_v1"
PURPOSE: Final[str] = "exam_import"
DRAFT_PROMPT_VERSION: Final[str] = "exam_import_draft_v2"
DRAFT_PURPOSE: Final[str] = "exam_import_draft"
TEXT_DRAFT_PURPOSE: Final[str] = "rubric_draft"
"""The same call for an exercise the teacher asked to draft (not pass 2 of an import)."""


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


@dataclass(frozen=True)
class ExerciseForDraft:
    """An imported exercise as pass 2 gets it."""

    label: str
    task: str
    """Markdown; its figures placed as `![…](figure:name)`."""
    max_points: Decimal
    point_step: Decimal
    points_proposed: bool
    sample_solution: str
    """Given (printed in the material or typed by the teacher); empty if none."""
    marking_scheme: str
    """Printed in the material, word for word; empty if none."""


@dataclass(frozen=True)
class FigureForDraft:
    name: str
    media_type: str
    data: bytes


def draft_request(
    exercise: ExerciseForDraft,
    figures: Sequence[FigureForDraft],
    pages: Sequence[tuple[int, bytes]],
    language: Language,
    problems: Sequence[str] = (),
    purpose: str = DRAFT_PURPOSE,
) -> AiRequest:
    """Pass 2 for one exercise; `pages` as (number in the material, PNG). With the `problems`
    of a rejected first result, the second attempt."""
    parts = prompt_parts(DRAFT_PROMPT_VERSION)
    none: str = parts["none"].substitute()
    blocks: list[Block] = [
        TextBlock(
            parts["exercise"].substitute(
                label=exercise.label,
                max_points=exercise.max_points,
                point_step=exercise.point_step,
                points_note=(
                    " " + parts["proposed_points"].substitute() if exercise.points_proposed else ""
                ),
                task=exercise.task,
                solution=exercise.sample_solution or none,
                marking_scheme=exercise.marking_scheme or none,
            )
        )
    ]
    for figure in figures:
        blocks += [
            TextBlock(parts["figure"].substitute(name=figure.name)),
            ImageBlock(media_type=figure.media_type, data=figure.data),
        ]
    for number, picture in pages:
        blocks += [
            TextBlock(parts["page"].substitute(number=number)),
            ImageBlock(media_type="image/png", data=picture),
        ]
    blocks.append(TextBlock(parts["instructions"].substitute()))
    if problems:
        blocks.append(TextBlock(parts["retry"].substitute(problems=problems_note(problems))))
    return AiRequest(
        purpose=purpose,
        prompt_version=DRAFT_PROMPT_VERSION,
        system=parts["system"].substitute(language=LANGUAGE_NAMES[language]),
        blocks=tuple(blocks),
        schema=draft_schema(),
        attempt=2 if problems else 1,
        material={
            "max_points": str(exercise.max_points),
            "solution_given": bool(exercise.sample_solution),
            "marking_scheme": exercise.marking_scheme,
        },
    )
