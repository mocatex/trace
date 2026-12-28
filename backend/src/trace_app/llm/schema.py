"""The JSON schemas of the AI's results: a grade (spec §7.3), made from the exercise's rubric;
the exercises found by the exam import (pass 1), and one exercise's rubric draft and checks
(pass 2, spec §4.1); the cohort pass's observations and warnings (spec §4.5).

A schema fixes the shape (for a grade also the criterion ids); the backend lets the AI correct
a result that doesn't fit it. What a schema can't say is checked afterwards: for a grade each
criterion once, points within its maximum and on the point step, the sum (`domain/grading.py`);
for an import the pages, pictures and areas (`domain/exam_import.py`), for a draft the rubric
(`domain/import_drafts.py`). The pseudonym isn't
fixed here, so the grade's schema is the same for every answer of the exercise.
"""

from trace_app.domain.cohort import OBSERVATION_TYPES
from trace_app.domain.grading import AI_FLAG_TYPES
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.domain.rubric import Rubric


def _object(properties: dict[str, JSONValue]) -> JSONObject:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def grade_schema(rubric: Rubric) -> JSONObject:
    criteria: list[JSONValue] = [criterion.id for criterion in rubric.criteria]
    flag_types: list[JSONValue] = list(AI_FLAG_TYPES)
    return _object(
        {
            "pseudonym": {"type": "string"},
            "transcription": {"type": "string"},
            "breakdown": {
                "type": "array",
                "items": _object(
                    {
                        "criterion_id": {"type": "string", "enum": criteria},
                        "points": {"type": "number"},
                        "comment": {"type": "string"},
                    }
                ),
            },
            "points": {"type": "number"},
            "feedback": {"type": "string"},
            "flags": {
                "type": "array",
                "items": _object(
                    {
                        "type": {"type": "string", "enum": flag_types},
                        "reason": {"type": "string"},
                        "region_hint": {"type": "string"},
                    }
                ),
            },
        }
    )


def import_schema() -> JSONObject:
    """Pass 1 of the exam import (spec §4.1): the exercises found in blank exam material."""
    number: JSONObject = {"type": "number"}
    text: JSONObject = {"type": "string"}
    return _object(
        {
            "exercises": {
                "type": "array",
                "items": _object(
                    {
                        "label": text,
                        "title": text,
                        "task": text,
                        "max_points": number,
                        "points_printed": {"type": "boolean"},
                        "sample_solution": text,
                        "rubric_text": text,
                        "pages": {"type": "array", "items": {"type": "integer"}},
                        "figures": {
                            "type": "array",
                            "items": _object(
                                {
                                    "name": text,
                                    "description": text,
                                    "page": {"type": "integer"},
                                    "box": _object(
                                        {
                                            "left": number,
                                            "top": number,
                                            "right": number,
                                            "bottom": number,
                                        }
                                    ),
                                    "picture": {"type": "integer"},
                                }
                            ),
                        },
                    }
                ),
            },
            "notes": {"type": "array", "items": text},
        }
    )


def draft_schema() -> JSONObject:
    """Pass 2 of the exam import (spec §4.1): one exercise's rubric draft, a sample solution
    where none is given, and what is wrong with the given task, solution and marking scheme."""
    text: JSONObject = {"type": "string"}
    return _object(
        {
            "sample_solution": text,
            "solution_findings": text,
            "corrected_solution": text,
            "rubric": _rubric(),
            "rubric_findings": text,
            "corrected_rubric": _rubric(),
            "task_findings": text,
            "corrected_task": text,
        }
    )


def _rubric() -> JSONObject:
    number: JSONObject = {"type": "number"}
    text: JSONObject = {"type": "string"}
    return _object(
        {
            "criteria": {
                "type": "array",
                "items": _object(
                    {
                        "id": text,
                        "description": text,
                        "max_points": number,
                        "levels": {
                            "type": "array",
                            "items": _object({"points": number, "when": text}),
                        },
                    }
                ),
            },
            "accepted_alternatives": {"type": "array", "items": text},
            "common_mistakes": {
                "type": "array",
                "items": _object({"description": text, "criterion": text, "deduction": number}),
            },
            "notes": text,
        }
    )


def cohort_schema() -> JSONObject:
    """The cohort pass's result: observations and consistency warnings, each naming the answers
    it is about by pseudonym (checked in `domain/cohort.py`)."""
    pseudonyms: JSONObject = {"type": "array", "items": {"type": "string"}}
    return _object(
        {
            "observations": {
                "type": "array",
                "items": _object(
                    {
                        "type": {"type": "string", "enum": list(OBSERVATION_TYPES)},
                        "description": {"type": "string"},
                        "pseudonyms": pseudonyms,
                    }
                ),
            },
            "consistency_warnings": {
                "type": "array",
                "items": _object({"description": {"type": "string"}, "pseudonyms": pseudonyms}),
            },
        }
    )
