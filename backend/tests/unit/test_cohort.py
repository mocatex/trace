"""The cohort pass's request (the exercise, then every graded answer as text, by pseudonym),
the checks its result must pass, and the fake grader's repeatable cohort pass."""

import json
from decimal import Decimal
from typing import Any

from tests.unit.test_prompting import exercise, texts
from trace_app.domain.cohort import CheckedCohort, Finding, check_cohort
from trace_app.llm.backend import ImageBlock
from trace_app.llm.cohort_prompt import (
    PROMPT_VERSION,
    CriterionPoints,
    GradedAnswer,
    cohort_request,
)
from trace_app.llm.fake import FakeBackend
from trace_app.llm.schema import cohort_schema

SENT: list[str] = ["AAAA-1111", "BBBB-2222", "CCCC-3333"]


def graded(pseudonym: str, points: str, transcription: str = "x = 5") -> GradedAnswer:
    return GradedAnswer(
        pseudonym=pseudonym,
        transcription=transcription,
        points=Decimal(points),
        breakdown=[
            CriterionPoints("k1", Decimal(points), Decimal(3), "Beziehung falsch"),
            CriterionPoints("k2", Decimal(0), Decimal(1), ""),
        ],
    )


def test_the_request_has_the_exercise_then_every_answer_as_text_by_pseudonym() -> None:
    request = cohort_request(
        exercise(task="Zeichne das ERD. ![ERD](figure:erd)"),
        [graded("AAAA-1111", "1.5"), graded("BBBB-2222", "3", "```code```")],
    )
    assert (request.purpose, request.prompt_version, request.attempt) == (
        "cohort",
        PROMPT_VERSION,
        1,
    )
    assert "German" in request.system
    text: str = texts(request.blocks)
    assert "Zeichne das ERD." in text
    assert "[k1] Entitäten und Beziehungen" in text
    assert "# The graded answers (2)" in text
    assert "## Answer AAAA-1111: 1.5 points" in text
    assert "- [k1] 1.5 of 3: Beziehung falsch" in text
    assert "- [k2] 0 of 1\n" in text
    assert "````\n```code```\n````" in text  # a student's fence can't end the block
    # The exercise's figures go in; the answers are text only.
    pictures: list[ImageBlock] = [b for b in request.blocks if isinstance(b, ImageBlock)]
    assert pictures == [ImageBlock(media_type="image/png", data=b"erd-picture")]
    assert request.schema == cohort_schema()


def test_a_second_attempt_says_what_was_wrong() -> None:
    request = cohort_request(exercise(), [graded("AAAA-1111", "1")], ["Warning 1 names ZZZZ"])
    assert request.attempt == 2
    assert "rejected:\n\n- Warning 1 names ZZZZ" in texts(request.blocks)


def test_findings_keep_each_pseudonym_once_in_their_order() -> None:
    checked: CheckedCohort = check_cohort(
        {
            "observations": [
                {
                    "type": "common_mistake",
                    "description": " Vorzeichen ",
                    "pseudonyms": [
                        "BBBB-2222",
                        "AAAA-1111",
                        "BBBB-2222",
                    ],
                },
                {"type": "rubric_gap", "description": "Lücke", "pseudonyms": []},
            ],
            "consistency_warnings": [
                {"description": "Gleicher Fehler", "pseudonyms": ["AAAA-1111", "CCCC-3333"]}
            ],
        },
        SENT,
    )
    assert checked.problems == []
    assert checked.findings == [
        Finding("common_mistake", "Vorzeichen", ("BBBB-2222", "AAAA-1111")),
        Finding("rubric_gap", "Lücke", ()),
        Finding("consistency", "Gleicher Fehler", ("AAAA-1111", "CCCC-3333")),
    ]


def test_unknown_pseudonyms_lonely_warnings_and_empty_descriptions_are_problems() -> None:
    checked: CheckedCohort = check_cohort(
        {
            "observations": [
                {"type": "common_mistake", "description": "", "pseudonyms": ["ZZZZ-9999"]}
            ],
            "consistency_warnings": [
                {"description": "Nur eine", "pseudonyms": ["AAAA-1111", "AAAA-1111"]}
            ],
        },
        SENT,
    )
    assert checked.findings is None
    assert checked.problems == [
        "Observation 1 names pseudonyms that weren't sent: ['ZZZZ-9999']",
        "Observation 1 has no description",
        "Warning 2 must name at least two answers",
    ]
    wrong: CheckedCohort = check_cohort({"observations": "none"}, SENT)
    assert (wrong.findings, len(wrong.problems)) == (None, 1)


def test_the_fake_grader_names_the_lowest_and_warns_when_far_apart() -> None:
    answers = [graded("AAAA-1111", "3"), graded("BBBB-2222", "0.5"), graded("CCCC-3333", "1")]
    reply = FakeBackend().ask(cohort_request(exercise(), answers))
    again = FakeBackend().ask(cohort_request(exercise(), answers))
    assert reply.output == again.output
    output: Any = reply.output
    assert [o["pseudonyms"] for o in output["observations"]] == [["BBBB-2222", "CCCC-3333"]]
    assert [w["pseudonyms"] for w in output["consistency_warnings"]] == [["AAAA-1111", "BBBB-2222"]]
    assert check_cohort(reply.output, SENT).problems == []
    many = [graded(f"P{n}", str(n / 2)) for n in range(9)]
    class_wide: Any = FakeBackend().ask(cohort_request(exercise(), many)).output
    assert [w["pseudonyms"] for w in class_wide["consistency_warnings"]] == [
        ["P8", "P0"],
        ["P7", "P4", "P1"],
    ]
    close = FakeBackend().ask(cohort_request(exercise(), answers[1:]))
    assert json.loads(close.raw)["consistency_warnings"] == []  # 0.5 apart: no warning
