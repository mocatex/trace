"""Types for values that can be stored as JSON."""

import json

from pydantic import BaseModel

type JSONValue = str | int | float | bool | list[JSONValue] | dict[str, JSONValue] | None
type JSONObject = dict[str, JSONValue]


def json_of(model: BaseModel) -> JSONObject:
    """A Pydantic model as a JSON object, e.g. to store it in a JSON column. Pydantic types
    `model_dump` loosely (`dict[str, Any]`); its JSON mode only ever returns JSON values."""
    dumped: JSONObject = model.model_dump(mode="json")  # ty: ignore[unsound-assignment]
    return dumped


def parse_json_object(text: str) -> JSONObject | None:
    """The JSON object in a text, e.g. one line of a program's JSON output; None if the text
    is no JSON object."""
    try:
        value: JSONValue = json.loads(text)  # ty: ignore[unsound-assignment]  # JSON only
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
