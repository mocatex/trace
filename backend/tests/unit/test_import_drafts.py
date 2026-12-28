"""The checks on the AI's rubric draft for one imported exercise (pass 2 of the import)."""

from decimal import Decimal
from typing import Any

from trace_app.domain.import_drafts import CheckedDraft, Given, check_draft
from trace_app.domain.rubric import FOLLOW_ON_DEFAULT
from trace_app.llm.schema import draft_schema

type Json = dict[str, Any]


def rubric(*points: float) -> Json:
    return {
        "criteria": [
            {"id": f"c{n}", "description": f"Part {n}", "max_points": p, "levels": []}
            for n, p in enumerate(points, start=1)
        ],
        "accepted_alternatives": [" ", "Mit while"],
        "common_mistakes": [],
        "notes": "",
    }


def result(**fields: Any) -> Json:  # noqa: ANN401 -- JSON
    return {
        "sample_solution": "int x = 1;",
        "solution_findings": "",
        "corrected_solution": "",
        "rubric": rubric(2, 2),
        "rubric_findings": "",
        "corrected_rubric": rubric(),
        "task_findings": "",
        "corrected_task": "",
    } | fields


def given(solution: bool = False, scheme: bool = False) -> Given:
    return Given(
        max_points=Decimal(4),
        point_step=Decimal("0.5"),
        language="de",
        solution=solution,
        marking_scheme=scheme,
    )


def test_a_good_draft_is_used_as_it_is() -> None:
    checked: CheckedDraft = check_draft(result(), given())

    assert checked.problems == ()
    assert checked.draft is not None
    assert checked.draft.sample_solution == "int x = 1;"
    assert [c.id for c in checked.draft.rubric.criteria] == ["c1", "c2"]
    assert checked.draft.rubric.accepted_alternatives == ["Mit while"]
    assert checked.draft.rubric.follow_on_errors == FOLLOW_ON_DEFAULT["de"]
    assert checked.draft.notes == []


def test_a_result_that_cant_be_used() -> None:
    assert check_draft({"rubric": "none"}, given()).draft is None
    no_criteria: CheckedDraft = check_draft(result(rubric=rubric()), given())
    assert (no_criteria.draft, no_criteria.problems) == (None, ("The rubric has no criteria",))
    bad_id: Json = rubric(4)
    bad_id["criteria"][0]["id"] = "not an id!"
    assert check_draft(result(rubric=bad_id), given()).draft is None
    unwritten: CheckedDraft = check_draft(result(sample_solution=" "), given())
    assert unwritten.draft is None
    assert "sample_solution is empty" in unwritten.problems[0]


def test_problems_of_the_ais_own_rubric_are_returned_with_the_draft() -> None:
    checked: CheckedDraft = check_draft(result(rubric=rubric(2, 1.25)), given())

    assert checked.draft is not None
    assert checked.problems == (
        "criterion c2: points must be multiples of 0.5",
        "The criteria add up to 3.25 points, not 4",
    )


def test_a_given_marking_scheme_is_kept_with_its_problems() -> None:
    checked: CheckedDraft = check_draft(
        result(
            rubric=rubric(2, 1),
            rubric_findings=" Ergibt 3 statt 4. ",
            corrected_rubric=rubric(2, 2),
        ),
        given(scheme=True),
    )

    assert checked.problems == ()
    assert checked.draft is not None
    [note] = checked.draft.notes
    assert (note.about, note.text, note.solution) == ("rubric", "Ergibt 3 statt 4.", None)
    assert note.rubric is not None
    assert [c.max_points for c in note.rubric.criteria] == [2, 2]


def test_a_suggested_rubric_with_problems_is_left_out() -> None:
    checked: CheckedDraft = check_draft(
        result(rubric_findings="Ergibt 3.", corrected_rubric=rubric(2, 1)), given(scheme=True)
    )

    assert checked.draft is not None
    [note] = checked.draft.notes
    assert note.rubric is None


def test_a_given_solution_is_never_replaced() -> None:
    checked: CheckedDraft = check_draft(
        result(
            sample_solution="written anyway",
            solution_findings="Falsch.",
            corrected_solution="int x = 2;",
            task_findings="Unklar.",
            rubric_findings="ignored: no marking scheme was given",
        ),
        given(solution=True),
    )

    assert checked.draft is not None
    assert checked.draft.sample_solution is None
    assert [(n.about, n.text, n.solution) for n in checked.draft.notes] == [
        ("task", "Unklar.", None),
        ("solution", "Falsch.", "int x = 2;"),
    ]


def test_the_schema_asks_for_every_field() -> None:
    schema: Json = draft_schema()

    assert schema["required"] == list(result())
    assert schema["properties"]["rubric"]["required"] == list(rubric())
