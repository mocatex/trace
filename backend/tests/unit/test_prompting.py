"""The grading request for one answer: the versioned prompt with the exercise, its figures in
place, the rubric and the answer, named only by its pseudonym."""

import base64
import hashlib
import json
from decimal import Decimal

from trace_app.domain.grading import GradeProblem
from trace_app.domain.json import JSONValue
from trace_app.domain.rubric import Criterion, Level, Mistake, Rubric
from trace_app.llm.backend import Block, GradeRequest, ImageBlock, TextBlock
from trace_app.llm.prompting import (
    PROMPT_VERSION,
    AnswerForGrading,
    ExerciseForGrading,
    Figure,
    exercise_blocks,
    grade_request,
    rubric_text,
    system_prompt,
)

RUBRIC = Rubric(
    criteria=[
        Criterion(
            id="k1",
            description="Entitäten und Beziehungen",
            max_points=Decimal(3),
            levels=[
                Level(points=Decimal(3), when="Alle richtig"),
                Level(points=Decimal("1.5"), when="Eine Beziehung falsch"),
            ],
        ),
        Criterion(id="k2", description="Kardinalitäten", max_points=Decimal(1)),
    ],
    accepted_alternatives=["Chen-Notation"],
    common_mistakes=[Mistake(description="1:n verkehrt", criterion="k2", deduction=Decimal("0.5"))],
    follow_on_errors="Folgefehler zählen nur einmal.",
    notes="Grosszügig bei der Schrift.",
)
ERD = Figure(media_type="image/png", data=b"erd-picture")
SOLUTION = Figure(media_type="image/webp", data=b"solution-picture")


def exercise(task: str = "Zeichne das ERD.", solution: str = "Siehe Bild.") -> ExerciseForGrading:
    return ExerciseForGrading(
        label="2a",
        title="ERD",
        task=task,
        sample_solution=solution,
        max_points=Decimal(4),
        point_step=Decimal("0.5"),
        rubric=RUBRIC,
        figures={"erd": ERD, "loesung": SOLUTION},
        language="de",
        address="sie",
    )


ANSWER = AnswerForGrading(pseudonym="K7M2-Q9XD", pictures=[b"part-1", b"part-2"])


def texts(blocks: list[Block] | tuple[Block, ...]) -> str:
    return "".join(b.text if isinstance(b, TextBlock) else "<picture>" for b in blocks)


def test_the_system_prompt_names_the_language_and_how_to_address_the_student() -> None:
    assert 'German and address the student formally, with "Sie"' in system_prompt("de", "sie")
    assert 'informally, with "du"' in system_prompt("de", "du")
    assert 'English and address the student as "you"' in system_prompt("en", "du")


def test_the_exercise_comes_with_its_points_task_solution_and_rubric() -> None:
    text: str = texts(exercise_blocks(exercise()))
    assert text.startswith("# Exercise 2a: ERD\n\nMaximum points: 4. Point step: 0.5.")
    assert "## Task\n\nZeichne das ERD.\n\n## Sample solution\n\nSiehe Bild." in text
    assert "## Rubric\n\nCriteria" in text


def test_figures_go_in_where_the_text_places_them_once_each() -> None:
    blocks: list[Block] = exercise_blocks(
        exercise(
            task="Ergänze:\n\n![Vorlage](figure:erd)\n\nund nochmals ![](figure:ERD).",
            solution="![Lösung](figure:loesung) ![](figure:fehlt)",
        )
    )
    assert [type(b).__name__ for b in blocks] == [
        "TextBlock",
        "ImageBlock",
        "TextBlock",
        "ImageBlock",
        "TextBlock",
    ]
    assert blocks[1] == ImageBlock(media_type="image/png", data=b"erd-picture")
    assert blocks[3] == ImageBlock(media_type="image/webp", data=b"solution-picture")
    text: str = texts(blocks)
    assert (
        'Ergänze:\n\n[Figure "erd": Vorlage]<picture>\n\nund nochmals [Figure "erd", shown above].'
        in text
    )
    assert '[Figure "loesung": Lösung]<picture> ![](figure:fehlt)' in text  # no such figure


def test_the_rubric_in_plain_words_with_each_criterions_id() -> None:
    assert rubric_text(RUBRIC) == (
        "Criteria (grade each one; the breakdown names it by its id):\n"
        "- [k1] Entitäten und Beziehungen (at most 3 points)\n"
        "  - 3 points: Alle richtig\n"
        "  - 1.5 points: Eine Beziehung falsch\n"
        "- [k2] Kardinalitäten (at most 1 point)\n"
        "\n"
        "Accepted alternatives (equally valid):\n"
        "- Chen-Notation\n"
        "\n"
        "Common mistakes:\n"
        "- 1:n verkehrt (deduct 0.5 points from [k2])\n"
        "\n"
        "Follow-on errors: Folgefehler zählen nur einmal.\n"
        "\n"
        "Notes: Grosszügig bei der Schrift."
    )


def test_the_teachers_clarification_comes_last_and_counts_first() -> None:
    plain: str = rubric_text(RUBRIC)
    clarified: str = rubric_text(
        RUBRIC.model_copy(update={"clarification": " Jede Notation zählt. "})
    )
    assert clarified.startswith(f"{plain}\n\nClarification by the teacher")
    assert clarified.endswith("the clarification counts: Jede Notation zählt.")


def test_the_answer_is_named_only_by_its_pseudonym_its_pictures_in_order() -> None:
    request: GradeRequest = grade_request(exercise(), ANSWER)
    assert request.prompt_version == PROMPT_VERSION
    assert request.attempt == 1
    assert request.pseudonym == "K7M2-Q9XD"
    assert texts(request.answer) == (
        "# The answer\n\nPseudonym: K7M2-Q9XD\n\n"
        "The student's answer, cut from the exam (2 pictures in order):<picture><picture>"
    )
    assert [b.data for b in request.answer if isinstance(b, ImageBlock)] == [b"part-1", b"part-2"]


def test_a_second_attempt_says_what_was_wrong() -> None:
    problem = GradeProblem("sum_mismatch", "`points` is 3, but the breakdown adds up to 2.5")
    request: GradeRequest = grade_request(exercise(), ANSWER, problems=[problem])
    assert request.attempt == 2
    last: Block = request.answer[-1]
    assert isinstance(last, TextBlock)
    assert last.text == (
        "Your previous result for this answer was rejected:\n\n"
        "- `points` is 3, but the breakdown adds up to 2.5\n\n"
        "Grade the answer again and return a corrected result."
    )


def test_the_schema_knows_the_criteria_and_is_the_same_for_every_answer() -> None:
    first: GradeRequest = grade_request(exercise(), ANSWER)
    other: GradeRequest = grade_request(exercise(), AnswerForGrading("AB12-CD34", [b"x"]))
    assert first.schema == other.schema
    assert first.exercise == other.exercise  # the part a backend can cache
    breakdown: JSONValue = first.schema["properties"]
    assert isinstance(breakdown, dict)
    assert breakdown["breakdown"] == {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "criterion_id": {"type": "string", "enum": ["k1", "k2"]},
                "points": {"type": "number"},
                "comment": {"type": "string"},
            },
            "required": ["criterion_id", "points", "comment"],
            "additionalProperties": False,
        },
    }


def test_the_stored_request_keeps_every_text_and_each_picture_by_its_checksum() -> None:
    record = grade_request(exercise(task="![](figure:erd)"), ANSWER).record()
    assert record["prompt_version"] == PROMPT_VERSION
    assert isinstance(record["system"], str)
    answer = record["answer"]
    assert isinstance(answer, list)
    assert answer[1] == {
        "type": "image",
        "media_type": "image/png",
        "sha256": hashlib.sha256(b"part-1").hexdigest(),
        "bytes": 6,
    }
    stored: str = json.dumps(record)
    assert "erd-picture" not in stored
    assert base64.b64encode(b"part-1").decode() not in stored
