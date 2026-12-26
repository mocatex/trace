"""The fake grader: repeatable results at no cost, with flags, broken results, delays and usage
limits on demand."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from trace_app.domain.grading import Checked, check_grade
from trace_app.domain.rubric import Criterion, Rubric
from trace_app.llm.backend import GradeReply, GradeRequest, UsageLimitError
from trace_app.llm.fake import FakeBackend, FakeSettings
from trace_app.llm.prompting import AnswerForGrading, ExerciseForGrading, grade_request

RUBRIC = Rubric(
    criteria=[
        Criterion(id="k1", description="Loop", max_points=Decimal(2)),
        Criterion(id="k2", description="Output", max_points=Decimal("1.5")),
    ]
)
EXERCISE = ExerciseForGrading(
    label="1",
    title=None,
    task="Write a loop.",
    sample_solution="for …",
    max_points=Decimal("3.5"),
    point_step=Decimal("0.5"),
    rubric=RUBRIC,
    figures={},
    language="en",
    address="sie",
)
PSEUDONYMS: list[str] = [f"AB{n:02d}-CDEF" for n in range(40)]


def request(pseudonym: str = "K7M2-Q9XD", attempt: int = 1) -> GradeRequest:
    first: GradeRequest = grade_request(EXERCISE, AnswerForGrading(pseudonym, [b"png"]))
    return replace(first, attempt=attempt)


def check(reply: GradeReply, pseudonym: str = "K7M2-Q9XD") -> Checked:
    return check_grade(reply.output, RUBRIC, Decimal("0.5"), pseudonym)


def test_the_same_answer_always_gets_the_same_result() -> None:
    fake = FakeBackend()
    assert fake.grade(request()) == fake.grade(request())
    reply: GradeReply = fake.grade(request())
    assert reply.model == "fake"
    assert reply.usage.input_tokens > 1500  # an answer picture and the prompt
    assert reply.usage.cost_usd is None


def test_its_results_pass_the_checks_unless_told_to_break_them() -> None:
    fake = FakeBackend(lambda: FakeSettings(invalid_percent=0))
    results: list[Checked] = [check(fake.grade(request(p)), p) for p in PSEUDONYMS]
    assert all(r.problems == [] for r in results)
    totals: set[Decimal] = {r.output.points for r in results if r.output is not None}
    assert len(totals) > 3  # not everyone gets the same


def test_broken_results_and_flags_on_demand() -> None:
    broken = FakeBackend(lambda: FakeSettings(invalid_percent=100, flag_percent=100))
    reply: GradeReply = broken.grade(request())
    assert [p.code for p in check(reply).problems] == ["sum_mismatch"]
    assert isinstance(reply.output, dict)
    assert reply.output["flags"] == [
        {
            "type": "ambiguous",
            "reason": "Test grader: this answer is flagged to try things out.",
            "region_hint": "",
        }
    ]


def test_some_answers_are_broken_on_the_second_attempt_too() -> None:
    fake = FakeBackend(lambda: FakeSettings(invalid_percent=50))

    def broken(pseudonym: str, attempt: int) -> bool:
        return check(fake.grade(request(pseudonym, attempt)), pseudonym).problems != []

    twice: list[bool] = [broken(p, 1) and broken(p, 2) for p in PSEUDONYMS]
    once: list[bool] = [broken(p, 1) and not broken(p, 2) for p in PSEUDONYMS]
    assert any(twice)
    assert any(once)


def test_it_writes_in_the_exams_language() -> None:
    german: GradeRequest = grade_request(
        replace(EXERCISE, language="de"),
        AnswerForGrading("K7M2-Q9XD", [b"png"]),
    )
    output = FakeBackend().grade(german).output
    assert isinstance(output, dict)
    assert str(output["feedback"]).startswith("Testbewertung")


def test_it_hits_the_usage_limit_on_demand() -> None:
    until: datetime = datetime.now(tz=UTC) + timedelta(minutes=1)
    limited = FakeBackend(lambda: FakeSettings(usage_limit_until=until))
    with pytest.raises(UsageLimitError) as raised:
        limited.grade(request())
    assert raised.value.resume_after == until
    over = FakeBackend(lambda: FakeSettings(usage_limit_until=datetime.now(tz=UTC)))
    assert over.grade(request()).output is not None


def test_it_can_be_slowed_down(monkeypatch: pytest.MonkeyPatch) -> None:
    waited: list[float] = []
    monkeypatch.setattr("trace_app.llm.fake.time.sleep", waited.append)
    FakeBackend(lambda: FakeSettings(delay_seconds=2.5)).grade(request())
    assert waited == [2.5]
