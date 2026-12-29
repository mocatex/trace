"""A student's report as one HTML file that needs nothing else (spec §4.7): styles, pictures
and, only if a text has formulas, KaTeX with its fonts are inside. It loads nothing from
elsewhere; its own Content-Security-Policy makes sure of that.

Every result is labeled provisional alike: the report doesn't say which ones the teacher
checked. Texts from students, the AI and the teacher are escaped; only the task and the sample
solution are HTML, from TRACE's Markdown renderer (domain/markdown.py).
"""

import base64
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Final

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup, escape

from trace_app.domain.exam_settings import Address, Language
from trace_app.domain.markdown import code_styles_css
from trace_app.reports.texts import date_text, texts_for

_FOLDER: Final[Path] = Path(__file__).parent
_CODE: Final[re.Pattern[str]] = re.compile(pattern=r"`([^`\n]+)`")
_FONT_SOURCES: Final[re.Pattern[str]] = re.compile(
    pattern=r'src:url\(fonts/([\w-]+\.woff2)\) format\("woff2"\)[^;}]*'
)


@dataclass(frozen=True)
class ReportCriterion:
    text: str
    points: Decimal
    max_points: Decimal | None
    """None if the rubric doesn't have this criterion any more."""
    comment: str


@dataclass(frozen=True)
class ReportExercise:
    label: str
    title: str | None
    task: str
    """HTML, like `solution`."""
    solution: str | None
    """None: the exam's reports don't show it."""
    pictures: list[str | None]
    """The answer's pictures as data addresses; None for a page that wasn't scanned."""
    blank: bool
    transcription: str
    """What the AI read; empty if there's nothing to show."""
    points: Decimal | None
    """None: no result yet (only in a preview)."""
    max_points: Decimal
    criteria: list[ReportCriterion]
    feedback: str


@dataclass(frozen=True)
class Report:
    language: Language
    address: Address
    student: str
    """First name, then last name."""
    exam_title: str
    exam_date: date
    exam_code: str
    course: str
    """ "m319 · INF23a"."""
    variant: str | None
    message: str
    """From the teacher to the class; empty: none."""
    points: Decimal
    max_points: Decimal
    top_points: Decimal
    """From here on the mark is a 6."""
    mark: Decimal | None
    exercises: list[ReportExercise]
    deadline: date | None = None
    preview: bool = False
    """Not released yet: a line on top says so."""


def data_address(data: bytes, media_type: str) -> str:
    """The file as an address that holds its content."""
    return f"data:{media_type};base64,{base64.b64encode(data).decode()}"


def render(report: Report) -> str:
    formulas: bool = any(
        'class="math' in html for e in report.exercises for html in (e.task, e.solution or "")
    )
    return (
        _environment()
        .get_template(name="report.html.j2")
        .render(
            report=report,
            t=texts_for(report.language, report.address),
            exam_date=date_text(report.exam_date, report.language),
            deadline=date_text(report.deadline, report.language) if report.deadline else None,
            code_styles=Markup(_light_code_styles()),
            katex_css=Markup(_katex_css()) if formulas else None,
            katex_js=Markup(_read("katex/katex.min.js")) if formulas else None,
        )
    )


def points_text(points: Decimal) -> str:
    """ "4", "2.5"; as in the app, never "4.0"."""
    return f"{points.normalize():f}"


def inline_code(text: str) -> Markup:
    """Escaped, with `code` in backticks as code, like the app shows it."""
    return Markup(_CODE.sub(repl=r"<code>\1</code>", string=str(escape(text))))


@cache
def _environment() -> Environment:
    environment = Environment(
        loader=FileSystemLoader(searchpath=_FOLDER / "templates"),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    environment.filters["points"] = points_text
    environment.filters["code"] = inline_code
    environment.filters["html"] = Markup  # only for the Markdown renderer's output
    return environment


def _read(name: str) -> str:
    return (_FOLDER / name).read_text(encoding="utf-8")


def _light_code_styles() -> str:
    """Without the dark ones: a report is always light, like the paper it's about."""
    lines: list[str] = code_styles_css().splitlines()
    return "\n".join(line for line in lines if not line.startswith((".dark", "/*")))


@cache
def _katex_css() -> str:
    """KaTeX's styles with its fonts inside (every browser of today reads WOFF2)."""

    def embedded(found: re.Match[str]) -> str:
        font: bytes = (_FOLDER / "katex" / "fonts" / str(found.group(1))).read_bytes()
        return f'src:url({data_address(font, "font/woff2")}) format("woff2")'

    return _FONT_SOURCES.sub(repl=embedded, string=_read("katex/katex.min.css"))
