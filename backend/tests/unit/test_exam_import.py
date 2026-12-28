"""Pass 1 of the exam import: the checks on the AI's result, the request, and the fake AI."""

from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from trace_app.domain.exam_import import (
    check_import,
    next_label,
    point_step_for,
    proposed_points,
)
from trace_app.ingestion.exam_material import Picture, Source
from trace_app.ingestion.pdf import page_texts
from trace_app.llm.backend import GraderError, ImageBlock, TextBlock
from trace_app.llm.fake import FakeBackend, FakeSettings
from trace_app.llm.import_prompting import PageForImport, import_request
from trace_app.llm.schema import import_schema

EXAM: Path = Path(__file__).parents[1] / "fixtures" / "exams" / "test1.pdf"

type Json = dict[str, Any]


def exercise(**fields: Any) -> Json:  # noqa: ANN401 -- JSON
    return {
        "label": "1",
        "title": "Schleifen",
        "task": "Berechne die Summe.",
        "max_points": 4,
        "points_printed": True,
        "sample_solution": "",
        "rubric_text": "",
        "pages": [1],
        "figures": [],
    } | fields


def figure(**fields: Any) -> Json:  # noqa: ANN401 -- JSON
    box: Json = {"left": 0.1, "top": 0.2, "right": 0.5, "bottom": 0.4}
    return {"name": "erd", "description": "", "page": 1, "box": box, "picture": 0} | fields


def problems(*exercises: Json, pages: int = 2, pictures: int = 0) -> tuple[str, ...]:
    """`pictures` Word pictures numbered 1 to n were sent."""
    numbers = range(1, pictures + 1)
    return check_import({"exercises": list(exercises), "notes": []}, pages, numbers).problems


def test_a_good_result_passes() -> None:
    checked = check_import(
        {"exercises": [exercise(figures=[figure()])], "notes": ["Seite 3 fehlt"]}, 2, ()
    )
    assert checked.problems == ()
    assert checked.output is not None
    assert checked.output.exercises[0].figures[0].box.right == 0.5
    assert checked.output.notes == ["Seite 3 fehlt"]


def test_what_a_schema_cant_say_is_checked() -> None:
    assert problems() == ("No exercise was returned",)
    assert problems(exercise(task=" ", max_points=0)) == (
        "Exercise 1 (1): its task is empty",
        "Exercise 1 (1): max_points must be above 0 and at most 1000",
    )
    assert problems(exercise(pages=[3])) == ("Exercise 1 (1): pages must be between 1 and 2",)
    assert problems(exercise(label="", figures=[figure(page=0)])) == (
        "Exercise 1 (no label), figure erd: page must be between 1 and 2",
    )
    assert problems(
        exercise(figures=[figure(box={"left": 0.5, "top": 0, "right": 0.4, "bottom": 1})])
    ) == (
        "Exercise 1 (1), figure erd: its box must lie within the page "
        "(0 <= left < right <= 1, 0 <= top < bottom <= 1)",
    )
    assert problems(exercise(figures=[figure(page=0, picture=2)]), pictures=1) == (
        "Exercise 1 (1), figure erd: there is no picture 2",
    )
    assert problems(exercise(figures=[figure(picture=1)]), pictures=1) == (
        "Exercise 1 (1), figure erd: give a page or a picture, not both",
    )


def test_a_figure_names_a_picture_by_its_number_not_its_place() -> None:
    """Picture 1 couldn't be read, so only picture 2 was sent."""
    result: Json = {"exercises": [exercise(figures=[figure(page=0, picture=2)])], "notes": []}
    assert check_import(result, 2, {2}).problems == ()
    assert check_import(
        {"exercises": [exercise(figures=[figure(page=0, picture=1)])], "notes": []}, 2, {2}
    ).problems == ("Exercise 1 (1), figure erd: there is no picture 1",)


def test_a_result_of_the_wrong_shape() -> None:
    checked = check_import({"exercises": [{"label": "1"}]}, 1, ())
    assert checked.output is None
    assert checked.problems[0].startswith("The result doesn't fit the schema: exercises.0.task")


def test_points_and_labels() -> None:
    assert point_step_for(Decimal("4"), Decimal("0.5")) == Decimal("0.5")
    assert point_step_for(Decimal("4.25"), Decimal("0.5")) == Decimal("0.25")
    assert point_step_for(Decimal("4.5"), Decimal("1")) == Decimal("0.5")
    assert proposed_points(Decimal("3.3"), Decimal("0.5")) == Decimal("3.5")
    assert proposed_points(Decimal("0.1"), Decimal("0.5")) == Decimal("0.5")
    assert next_label(set()) == "1"
    assert next_label({"1", "2a", "2b", "Bonus"}) == "3"


def test_the_request_has_every_page_then_the_sources_and_pictures() -> None:
    pages = [
        PageForImport(picture=b"p1", source='From "a.pdf", page 1.', text="Aufgabe 1 $x$"),
        PageForImport(picture=b"p2", source='The screenshot "b.png".'),
    ]
    request = import_request(
        pages,
        [Source(name="a.tex", text="\\section{A}")],
        [Picture(number=1, data=b"w", media_type="image/jpeg")],
        language="de",
    )
    kinds: list[str] = [type(block).__name__ for block in request.blocks]
    assert kinds == [
        "TextBlock", "ImageBlock", "TextBlock", "ImageBlock", "TextBlock",
        "TextBlock", "ImageBlock", "TextBlock",
    ]  # fmt: skip
    first, second, source, picture, last = (
        request.blocks[0], request.blocks[2], request.blocks[4], request.blocks[5],
        request.blocks[7],
    )  # fmt: skip
    assert isinstance(first, TextBlock)
    assert first.text.startswith('# Page 1\n\nFrom "a.pdf", page 1.\n\nThe PDF\'s own text')
    assert "Aufgabe 1 $x$" in first.text
    assert isinstance(second, TextBlock)
    assert second.text == '# Page 2\n\nThe screenshot "b.png".'
    assert isinstance(source, TextBlock)
    assert source.text.startswith("# Source file: a.tex")
    assert isinstance(picture, TextBlock)
    assert picture.text == "# Picture 1 (embedded in a Word file)"
    assert isinstance(request.blocks[6], ImageBlock)
    assert isinstance(last, TextBlock)
    assert last.text.startswith("Read the exam above")
    assert "in German" in request.system
    assert "LaTeX ($…$ or $$…$$)" in request.system
    assert request.schema == import_schema()
    assert (request.purpose, request.prompt_version, request.attempt) == (
        "exam_import",
        "exam_import_v1",
        1,
    )
    assert request.material == {"pages": ["Aufgabe 1 $x$", ""], "sources": ["\\section{A}"]}
    assert "material" not in request.record()


def test_the_second_attempt_lists_the_problems() -> None:
    request = import_request([], [], [], language="en", problems=["No exercise was returned"])
    last = request.blocks[-1]
    assert isinstance(last, TextBlock)
    assert last.text.endswith("for the whole exam:\n\n- No exercise was returned")
    assert request.attempt == 2
    assert "in English" in request.system


def test_the_fake_reads_the_headings_of_the_test_exam() -> None:
    texts: list[str] = page_texts(EXAM)
    pages = [PageForImport(picture=b"", source="", text=text) for text in texts]
    reply = FakeBackend().ask(import_request(pages, [], [], language="de"))
    checked = check_import(reply.output, pages=3, pictures=())
    assert checked.output is not None
    found = [(e.label, e.title, e.max_points, e.pages) for e in checked.output.exercises]
    assert found == [
        ("1", "Variablen und Ausgabe", 4, [1]),
        ("2", "Methode mit Bedingung", 5, [2]),
        ("3", "Summe mit einer Schleife", 6, [3]),
    ]
    assert checked.output.exercises[1].task.startswith("Schreibe die Methode istVolljaehrig")


def test_the_fake_makes_one_exercise_of_material_without_headings() -> None:
    pages = [PageForImport(picture=b"", source="", text="Erkläre Rekursion.")]
    reply = FakeBackend().ask(import_request(pages, [], [], language="de"))
    checked = check_import(reply.output, pages=1, pictures=())
    assert checked.output is not None
    only = checked.output.exercises[0]
    assert (only.label, only.task, only.points_printed) == ("", "Erkläre Rekursion.", False)


def test_the_fake_only_imports() -> None:
    request = import_request([], [], [], language="de")
    other = replace(request, purpose="rubric_draft")
    with pytest.raises(GraderError, match="can't do rubric_draft"):
        FakeBackend(lambda: FakeSettings()).ask(other)
