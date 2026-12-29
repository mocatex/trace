"""A student's report as one HTML file that needs nothing else (spec §4.7): styles, pictures
and, only if a text has formulas, KaTeX with its fonts are inside. It loads nothing from
elsewhere; its own Content-Security-Policy makes sure of that.

In the first report every result is labeled provisional alike: it doesn't say which ones the
teacher checked. The final report has no form to contest, and shows what was graded again. Texts
from students, the AI and the teacher are escaped; only the task and the sample solution are
HTML, from TRACE's Markdown renderer (domain/markdown.py).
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

from trace_app.domain import veto_file
from trace_app.domain.exam_settings import Address, Language
from trace_app.domain.markdown import code_styles_css
from trace_app.reports.texts import Texts, date_text, texts_for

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
class Regraded:
    """The student contested the exercise, and the teacher graded it again."""

    reason: str
    """The student's words."""
    before: Decimal | None
    """The points in the first report."""


@dataclass(frozen=True)
class ReportExercise:
    id: int
    label: str
    title: str | None
    task: str
    """HTML, like `solution`."""
    solution: str | None
    """None: the exam's reports don't show it."""
    pictures: list[str | None]
    """The answer's pictures as data addresses; None for a page that wasn't scanned, or whose
    picture was deleted by hand."""
    blank: bool
    transcription: str
    """What the AI read; empty if there's nothing to show."""
    points: Decimal | None
    """None: no result yet (only in a preview)."""
    max_points: Decimal
    criteria: list[ReportCriterion]
    feedback: str
    """After a veto: the teacher's answer to the student."""
    regraded: Regraded | None = None


@dataclass(frozen=True)
class Contest:
    """The form a student contests exercises with; it makes the veto file (spec §8.1)."""

    token: str
    """Says whose report it is, without the name."""
    hand_in: str
    """Where the file goes, in the teacher's words."""
    deadline: date | None
    """The last day; None: not set yet."""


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
    contest: Contest | None
    """None: the final report, where nothing can be contested any more."""
    preview: bool = False
    """Not released yet: a line on top says so."""


def data_address(data: bytes, media_type: str) -> str:
    """The file as an address that holds its content."""
    return f"data:{media_type};base64,{base64.b64encode(data).decode()}"


def render(report: Report) -> str:
    formulas: bool = any(
        'class="math' in html for e in report.exercises for html in (e.task, e.solution or "")
    )
    contest: Contest | None = report.contest
    t: Texts = texts_for(report.language, report.address)
    return (
        _environment()
        .get_template(name="report.html.j2")
        .render(
            report=report,
            t=t,
            exam_date=date_text(report.exam_date, report.language),
            deadline=date_text(contest.deadline, report.language)
            if contest is not None and contest.deadline is not None
            else None,
            min_letters=veto_file.MIN_REASON_LETTERS,
            max_length=veto_file.MAX_REASON_LENGTH,
            form=_form(report, contest, t) if contest is not None else None,
            code_styles=Markup(_light_code_styles()),
            katex_css=Markup(_katex_css()) if formulas else None,
            katex_js=Markup(_read("katex/katex.min.js")) if formulas else None,
        )
    )


def _form(report: Report, contest: Contest, t: Texts) -> dict[str, object]:
    """What the form's script needs (templates/report.js)."""
    deadline: date | None = contest.deadline
    return {
        "format": veto_file.FORMAT,
        "version": veto_file.VERSION,
        "exam_code": report.exam_code,
        "report_token": contest.token,
        "deadline": deadline.isoformat() if deadline else None,
        "min_letters": veto_file.MIN_REASON_LETTERS,
        "exercises": [{"id": str(e.id), "label": e.label} for e in report.exercises],
        "texts": {
            "chosen_one": t.chosen_one,
            "chosen": t.chosen,
            "none_chosen": t.none_chosen,
            "created": t.created,
            "copied": t.copied,
            "copy_by_hand": t.copy_by_hand,
        },
    }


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
