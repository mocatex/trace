"""Types for values that can be stored as JSON."""

from pydantic import BaseModel

type JSONValue = str | int | float | bool | list[JSONValue] | dict[str, JSONValue] | None
type JSONObject = dict[str, JSONValue]


def json_of(model: BaseModel) -> JSONObject:
    """A Pydantic model as a JSON object, e.g. to store it in a JSON column. Pydantic types
    `model_dump` loosely (`dict[str, Any]`); its JSON mode only ever returns JSON values."""
    dumped: JSONObject = model.model_dump(mode="json")  # ty: ignore[unsound-assignment]
    return dumped
