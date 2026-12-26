"""The JSON schema of a grading result (spec §7.3), made from the exercise's rubric.

It fixes the shape and the criterion ids; the backend lets the AI correct a result that
doesn't fit it. What a schema can't say (each criterion once, points within its maximum and on
the point step, the sum) is checked afterwards (`domain/grading.py`). The pseudonym isn't fixed
here, so the schema is the same for every answer of the exercise.
"""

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
