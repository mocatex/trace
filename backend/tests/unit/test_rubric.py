from decimal import Decimal

import pytest
from pydantic import ValidationError

from trace_app.domain.json import json_of
from trace_app.domain.rubric import (
    Criterion,
    Level,
    Mistake,
    Rubric,
    differ_only_in_clarification,
    new_rubric,
    problems,
)

FOUR: Decimal = Decimal(4)
HALF: Decimal = Decimal("0.5")


def criterion(id: str, points: str, *levels: tuple[str, str]) -> Criterion:
    return Criterion(
        id=id,
        description=f"Criterion {id}",
        max_points=Decimal(points),
        levels=[Level(points=Decimal(p), when=w) for p, w in levels],
    )


def codes(rubric: Rubric) -> list[str]:
    return [p.code for p in problems(rubric, max_points=FOUR, point_step=HALF)]


def test_a_complete_rubric_has_no_problems() -> None:
    rubric = Rubric(
        criteria=[
            criterion("setup", "3", ("3", "all right"), ("1.5", "idea right")),
            criterion("result", "1"),
        ],
        common_mistakes=[Mistake(description="Sign", criterion="setup", deduction=HALF)],
    )
    assert problems(rubric, max_points=FOUR, point_step=HALF) == []


def test_a_clarification_leaves_the_rubric_the_same_for_points_given_on_it() -> None:
    stored = json_of(model=Rubric(criteria=[criterion("setup", "4")]))
    clarified = {**stored, "clarification": "Any loop counts."}
    old = {k: v for k, v in stored.items() if k != "clarification"}  # stored before it existed
    assert differ_only_in_clarification(clarified, stored)
    assert differ_only_in_clarification(clarified, old)
    assert not differ_only_in_clarification(clarified, {**stored, "notes": "Strict."})


def test_a_new_rubric_says_follow_on_errors_count_once() -> None:
    assert "nur einmal" in new_rubric(language="de").follow_on_errors
    assert "only once" in new_rubric(language="en").follow_on_errors
    assert codes(new_rubric(language="de")) == ["no_criteria"]


def test_points_must_add_up_to_the_exercise() -> None:
    found = problems(Rubric(criteria=[criterion("a", "3")]), max_points=FOUR, point_step=HALF)
    assert [(p.code, p.points) for p in found] == [("points_dont_add_up", Decimal(3))]


def test_criterion_problems() -> None:
    rubric = Rubric(
        criteria=[
            criterion("a", "2.25"),  # off the 0.5 step
            criterion("a", "1.75", ("2", "too much"), ("0.25", "off step"), ("1", "")),
            Criterion(id="b", max_points=Decimal(0)),  # unfinished
        ]
    )
    assert codes(rubric) == [
        "duplicate_criterion",
        "criterion_off_step",
        "duplicate_criterion",
        "criterion_off_step",
        "level_above_maximum",
        "level_off_step",
        "level_without_description",
        "criterion_without_description",
        "criterion_without_points",
    ]


def test_mistake_problems() -> None:
    rubric = Rubric(
        criteria=[criterion("a", "4")],
        common_mistakes=[
            Mistake(description="x", criterion="nope", deduction=HALF),
            Mistake(description="", criterion="a", deduction=Decimal(0)),
            Mistake(description="x", criterion="a", deduction=Decimal(5)),
            Mistake(description="x", criterion="a", deduction=Decimal("0.25")),
        ],
    )
    assert codes(rubric) == [
        "mistake_unknown_criterion",
        "mistake_without_description",
        "mistake_without_deduction",
        "mistake_above_maximum",
        "mistake_off_step",
    ]


def test_problems_say_where_they_are() -> None:
    rubric = Rubric(
        criteria=[criterion("a", "2"), criterion("b", "2", ("1", "ok"), ("0.25", "off step"))],
        common_mistakes=[
            Mistake(description="x", criterion="a", deduction=HALF),
            Mistake(description="", criterion="b", deduction=HALF),
        ],
    )
    found = problems(rubric, max_points=FOUR, point_step=HALF)
    where = [(p.code, p.criterion_index, p.level_index, p.mistake_index) for p in found]
    assert where == [
        ("level_off_step", 1, 1, None),
        ("mistake_without_description", None, None, 1),
    ]


def test_the_shape_is_checked_even_for_drafts() -> None:
    with pytest.raises(expected_exception=ValidationError):
        Rubric.model_validate(obj={"criteria": [{"id": "has space", "max_points": 1}]})
    with pytest.raises(expected_exception=ValidationError):
        Rubric.model_validate(obj={"criterias": []})  # unknown field
