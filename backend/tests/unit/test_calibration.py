"""Calibration examples (M10 step 2): which answers TRACE suggests, the checks of the teacher's
points, and how the examples go into the grading prompt."""

from dataclasses import replace
from decimal import Decimal

from tests.unit.test_prompting import RUBRIC, exercise, texts
from trace_app.domain.calibration import Candidate, replacement, suggest
from trace_app.domain.grading import points_problems
from trace_app.llm.backend import ImageBlock
from trace_app.llm.prompting import ExampleForGrading, exercise_blocks


def answers(*inks: float) -> list[Candidate]:
    return [Candidate(sheet_id=n, ink=ink) for n, ink in enumerate(inks, start=1)]


def test_suggests_a_short_a_medium_and_a_long_answer() -> None:
    # Sheet ids 1..9 with ink growing with the id, given in a shuffled order.
    found: list[Candidate] = answers(*[0.1 * n for n in range(1, 10)])
    assert suggest(list(reversed(found))) == [2, 5, 8]
    assert suggest(answers(0.3, 0.1)) == [2, 1]  # fewer than 3: all of them, shortest first


def test_another_answer_comes_from_the_same_part_then_the_nearest() -> None:
    found: list[Candidate] = answers(*[0.1 * n for n in range(1, 10)])
    # Short part: 1, 2, 3. Instead of 2: 3, then (wrapping) 1.
    assert replacement(found, taken=[2, 5, 8], replaced=2) == 3
    assert replacement(found, taken=[3, 5, 8], replaced=3) == 1
    # The whole short part taken: the nearest free one by length.
    assert replacement(found, taken=[1, 2, 3, 5, 8], replaced=2) == 4
    assert replacement(answers(0.1, 0.2), taken=[1, 2], replaced=1) is None


def test_the_teachers_points_must_fit_the_rubric() -> None:
    criteria: list[str] = [c.id for c in RUBRIC.criteria]
    full: dict[str, Decimal] = {c.id: c.max_points for c in RUBRIC.criteria}
    assert points_problems(RUBRIC, Decimal("0.5"), full) == []
    first: str = criteria[0]
    problems: list[str] = points_problems(
        RUBRIC,
        Decimal("0.5"),
        {first: Decimal("0.25"), "nope": Decimal(1)},
    )
    assert "There is no criterion 'nope'" in problems
    assert f"Criterion {first!r}: 0.25 isn't a multiple of 0.5" in problems
    assert any("has no points" in p for p in problems)
    too_many: dict[str, Decimal] = full | {first: full[first] + 1}
    assert "isn't between 0 and" in points_problems(RUBRIC, Decimal("0.5"), too_many)[0]


def test_examples_follow_the_rubric_in_the_exercise_part_of_the_request() -> None:
    first, *others = RUBRIC.criteria
    example = ExampleForGrading(
        pictures=[b"example-1"],
        points=[(first.id, first.max_points - 1), *((c.id, c.max_points) for c in others)],
        comment="Die Einheit fehlt.",
    )
    blocks = exercise_blocks(replace(exercise(), examples=[example, replace(example, comment="")]))
    text: str = texts(blocks)
    assert text.index("## Rubric") < text.index("# How the teacher grades this exercise: 2")
    assert "## Example 1: 3 of 4 points" in text
    assert f"- [{first.id}] {first.max_points - 1} of {first.max_points}" in text
    assert "The teacher's note: Die Einheit fehlt." in text
    assert text.count("The teacher's note") == 1  # the second example has no comment
    assert sum(isinstance(b, ImageBlock) and b.data == b"example-1" for b in blocks) == 2
    assert "# How the teacher grades" not in texts(exercise_blocks(exercise()))
