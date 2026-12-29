"""The student report as one HTML file (spec §4.7): it holds everything it shows, says what is
provisional, and runs nothing a text from outside brings along."""

import os
import re
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from trace_app.domain import markdown
from trace_app.domain.veto_file import VetoFile, is_reason
from trace_app.reports.render import (
    Contest,
    Regraded,
    Report,
    ReportCriterion,
    ReportExercise,
    inline_code,
    points_text,
    render,
)

EXERCISE = ReportExercise(
    id=14,
    label="1",
    title="Loops",
    task=markdown.to_html(text="Sum up **all** numbers."),
    solution=None,
    pictures=["data:image/webp;base64,AAAA", None],
    blank=False,
    transcription="for i in x",
    points=Decimal("2.50"),
    max_points=Decimal(4),
    criteria=[
        ReportCriterion(
            text="Uses a `for` loop",
            points=Decimal("1.5"),
            max_points=Decimal(2),
            comment="Starts at 1, not at 0.",
        )
    ],
    feedback="Good start.",
)
CONTEST = Contest(token="kT3vX9aQ2m", hand_in="Upload it in Teams.", deadline=None)
REPORT = Report(
    language="en",
    address="sie",
    student="Anna Müller",
    exam_title="Test 1",
    exam_date=date(2026, 10, 27),
    exam_code="M319-INF23A-01",
    course="m319 · INF23a",
    variant=None,
    message="",
    points=Decimal("2.5"),
    max_points=Decimal(4),
    top_points=Decimal(4),
    mark=Decimal("4.13"),
    exercises=[EXERCISE],
    contest=CONTEST,
)
FIXTURES: Path = Path(__file__).parents[1] / "fixtures" / "reports"


def body(html: str) -> str:
    """What the student reads, without styles, scripts and tags."""
    shown: str = re.sub(r"<(style|script)\b.*?</\1>", "", html, flags=re.DOTALL)
    return " ".join(re.sub(r"<[^>]+>", " ", shown).split())


def test_a_report_says_everything_about_the_result() -> None:
    text: str = body(render(REPORT))
    for part in (
        "Anna Müller",
        "27 October 2026",
        "4.13",
        "2.5 / 4",
        "Provisional, AI-assisted assessment",
        "What the AI read",
        "Starts at 1, not at 0.",
        "1.5 / 2",
        "Good start.",
        "This page of your exam wasn't scanned.".replace("'", "&#39;"),
        "It can be higher or lower.",
    ):
        assert part in text, part
    assert "Message from your teacher" not in text
    assert "Sample solution" not in text
    assert "give a 6" not in text  # only worth saying below the maximum
    assert "Preview" not in text


def test_a_report_loads_nothing_from_elsewhere() -> None:
    formula: str = markdown.to_html(text="Solve $x^2 = 4$.")
    html: str = render(replace(REPORT, exercises=[replace(EXERCISE, task=formula)]))
    assert "default-src 'none'" in html
    page: str = re.sub(r"<script\b.*?</script>", "", html, flags=re.DOTALL)  # KaTeX's code
    assert not re.search(r"""(src|href)=["'](?!data:|#)""", page)
    assert set(re.findall(r"url\((\w+)", html)) == {"data"}
    assert html.count("font/woff2") == 20


def test_formulas_bring_katex_along_and_only_they_do() -> None:
    assert "katex.render" in render(REPORT)  # the report's own few lines, for no formula
    assert len(render(REPORT)) < 60_000
    solution: str = markdown.to_html(text="$$\\sum_i i$$")
    assert len(render(replace(REPORT, exercises=[replace(EXERCISE, solution=solution)]))) > 500_000


def test_texts_from_outside_stay_text() -> None:
    bad: str = "<script>alert(1)</script>"
    html: str = render(
        replace(
            REPORT,
            student=bad,
            message=bad,
            exam_title=bad,
            exercises=[
                replace(
                    EXERCISE,
                    title=bad,
                    transcription=bad,
                    feedback=f"`{bad}`",
                    criteria=[ReportCriterion(bad, Decimal(0), None, bad)],
                )
            ],
        )
    )
    assert "<script>alert" not in html
    assert "<code>&lt;script&gt;alert(1)&lt;/script&gt;</code>" in html


@pytest.mark.parametrize(
    argnames=("address", "said", "not_said"),
    argvalues=[("du", "Deine Antwort", "Ihre Antwort"), ("sie", "Ihre Antwort", "Deine Antwort")],
)
def test_a_german_report_addresses_the_student_like_the_feedback(
    address: str, said: str, not_said: str
) -> None:
    report = replace(REPORT, language="de", address="du" if address == "du" else "sie")
    text: str = body(render(report))
    assert said in text
    assert not_said not in text
    assert not re.search(r"\b(deine?r?|du|dir)\b", text, re.IGNORECASE) or address == "du"
    assert "27.10.2026" in text
    assert "Provisorische, KI-gestützte Bewertung" in text


def test_the_final_report_shows_what_was_graded_again() -> None:
    again = replace(EXERCISE, regraded=Regraded("Line 2 <is> right", Decimal("1.50")))
    html: str = render(replace(REPORT, contest=None, exercises=[again, EXERCISE]))
    text: str = body(html)
    for part in (
        "Final assessment, AI-assisted",
        "2.5 of 4 points Graded again",
        "Line 2 &lt;is&gt; right",
        "In the first report: 1.5 of 4 points.",
        "Your teacher&#39;s answer Good start.",
        "Feedback Good start.",
        "This is the final result.",
    ):
        assert part in text, part
    assert "rovisional," not in text
    assert "contest-" not in html[html.index("<main>") :]
    assert "katex.render" in html


def test_what_is_missing_in_a_preview() -> None:
    open_one = replace(EXERCISE, points=None, criteria=[], feedback="", transcription="")
    text: str = body(render(replace(REPORT, mark=None, exercises=[open_one], preview=True)))
    assert "hasn&#39;t been released" in text
    assert "no result yet" in text
    assert "there is no mark" in text
    assert "What the AI read" not in text


def test_fewer_points_than_the_maximum_for_a_6_are_explained() -> None:
    text: str = body(render(replace(REPORT, top_points=Decimal("3.5"))))
    assert "3.5 points or more give a 6." in text


def test_a_deadline_is_named_once_there_is_one() -> None:
    assert "You can contest until 10 November 2026." in body(
        render(replace(REPORT, contest=replace(CONTEST, deadline=date(2026, 11, 10))))
    )


def test_points_and_code_are_written_as_in_the_app() -> None:
    assert [points_text(Decimal(p)) for p in ("4.00", "2.50", "0", "10")] == ["4", "2.5", "0", "10"]
    assert inline_code("a `b<c` & d") == "a <code>b&lt;c</code> &amp; d"


def test_the_form_s_script_is_tested_on_the_page_a_report_has() -> None:
    """frontend/src/reportsForm.test.ts runs templates/report.js on this page, without styles.
    After a change to the template: UPDATE_FIXTURES=1 uv run pytest tests/unit/test_report.py"""
    report = replace(
        REPORT,
        exercises=[EXERCISE, replace(EXERCISE, id=15, label="2a", title="<Classes>")],
        contest=replace(CONTEST, deadline=date(2026, 11, 10)),
    )
    html: str = render(report)
    page: str = html[html.index("<main>") : html.index("<script>")]
    file: Path = FIXTURES / "form.html"
    if "UPDATE_FIXTURES" in os.environ:
        file.write_text(page, encoding="utf-8")
    assert page == file.read_text(encoding="utf-8")


def test_trace_reads_the_file_the_form_makes() -> None:
    """The same file as in reportsForm.test.ts, which checks that the form makes it."""
    file = VetoFile.model_validate_json((FIXTURES / "veto.json").read_text(encoding="utf-8"))
    assert file.report_token == "kT3vX9aQ2m"
    assert [(i.exercise_id, i.exercise_label) for i in file.items] == [("14", "1"), ("15", "2a")]
    assert file.created_at.utcoffset() is not None


@pytest.mark.parametrize(
    argnames=("text", "enough"),
    argvalues=[
        ("-", False),
        ("... --- !!! ???", False),
        ("too short", False),
        ("Zeile 2 ist richtig", True),
        ("Üben à 100", False),
        ("Übung à 1000", True),
    ],
)
def test_a_reason_needs_some_letters(text: str, enough: bool) -> None:
    assert is_reason(text) is enough
