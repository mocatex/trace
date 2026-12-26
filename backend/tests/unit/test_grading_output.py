"""The AI's result for one answer, checked against the rubric (spec §7.4)."""

from decimal import Decimal
from typing import Any

import pytest

from trace_app.domain.grading import Checked, check_grade, problems_note
from trace_app.domain.points import points_text
from trace_app.domain.rubric import Criterion, Rubric

RUBRIC = Rubric(
    criteria=[
        Criterion(id="k1", description="Loop", max_points=Decimal(2)),
        Criterion(id="k2", description="Output", max_points=Decimal("1.5")),
    ]
)
STEP = Decimal("0.5")
PSEUDONYM = "K7M2-Q9XD"


def result(**changes: Any) -> dict[str, Any]:  # noqa: ANN401
    valid: dict[str, Any] = {
        "pseudonym": PSEUDONYM,
        "transcription": "for i in range(3):\n    print(i)",
        "breakdown": [
            {"criterion_id": "k1", "points": 2, "comment": ""},
            {"criterion_id": "k2", "points": 0.5, "comment": "Prints 0 to 2, not 1 to 3."},
        ],
        "points": 2.5,
        "feedback": "Good loop. Check where the count starts.",
        "flags": [],
    }
    return valid | changes


def checked(raw: Any, step: Decimal = STEP) -> Checked:  # noqa: ANN401
    return check_grade(raw, RUBRIC, step, PSEUDONYM)


def codes(raw: Any, step: Decimal = STEP) -> list[str]:  # noqa: ANN401
    return [problem.code for problem in checked(raw, step).problems]


def test_a_valid_result_passes_with_exact_points() -> None:
    passed: Checked = checked(result())
    assert passed.problems == []
    assert passed.output is not None
    assert [item.points for item in passed.output.breakdown] == [Decimal(2), Decimal("0.5")]
    assert passed.output.points == Decimal("2.5")


def test_flags_and_unknown_fields() -> None:
    flag = {"type": "unreadable", "reason": "Last line", "region_hint": "bottom"}
    passed: Checked = checked(result(flags=[flag], confidence=0.9))  # extra fields are ignored
    assert passed.output is not None
    assert passed.output.flags[0].type == "unreadable"
    assert codes(result(flags=[{"type": "sure", "reason": ""}])) == ["invalid_shape"]


@pytest.mark.parametrize(
    argnames="raw",
    argvalues=[
        "not an object",
        {"pseudonym": PSEUDONYM},
        result(points="many"),
        result(breakdown=[{"criterion_id": "k1"}]),
    ],
)
def test_a_result_of_another_shape_is_rejected(raw: Any) -> None:  # noqa: ANN401
    rejected: Checked = checked(raw)
    assert rejected.output is None
    assert [problem.code for problem in rejected.problems] == ["invalid_shape"]


def test_each_criterion_exactly_once() -> None:
    k1 = {"criterion_id": "k1", "points": 2, "comment": ""}
    k2 = {"criterion_id": "k2", "points": 1, "comment": ""}
    k3 = {"criterion_id": "k3", "points": 0, "comment": ""}
    assert codes(result(breakdown=[k1], points=2)) == ["missing_criterion"]
    assert codes(result(breakdown=[k1, k1, k2], points=5)) == ["duplicate_criterion"]
    assert codes(result(breakdown=[k1, k2, k3], points=3)) == ["unknown_criterion"]


def test_points_within_the_maximum_and_on_the_step() -> None:
    def with_k2(points: float) -> dict[str, Any]:
        return result(
            breakdown=[
                {"criterion_id": "k1", "points": 2, "comment": ""},
                {"criterion_id": "k2", "points": points, "comment": ""},
            ],
            points=2 + points,
        )

    assert codes(with_k2(2)) == ["points_above_max"]
    assert codes(with_k2(0.75)) == ["points_off_step"]
    assert codes(with_k2(0.75), step=Decimal("0.25")) == []
    assert codes(with_k2(-0.5)) == ["points_negative"]


def test_the_total_is_the_sum_and_the_pseudonym_the_one_sent() -> None:
    assert codes(result(points=3)) == ["sum_mismatch"]
    assert codes(result(pseudonym="K7M2-Q9XO")) == ["wrong_pseudonym"]


def test_the_problems_are_told_to_the_ai_plainly() -> None:
    note: str = problems_note(checked(result(points=3, pseudonym="X")).problems)
    assert note == (
        "- The pseudonym must be exactly 'K7M2-Q9XD', not 'X'\n"
        "- `points` is 3, but the breakdown adds up to 2.5"
    )


def test_points_are_written_as_people_write_them() -> None:
    assert [points_text(Decimal(p)) for p in ("4.50", "3.00", "0.25", "10", "0")] == [
        "4.5",
        "3",
        "0.25",
        "10",
        "0",
    ]
