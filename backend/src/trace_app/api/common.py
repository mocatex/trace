"""Request and response shapes shared by several routers."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Markdown = Annotated[str, StringConstraints(max_length=20_000)]
"""A task or sample solution."""


class IdsIn(BaseModel):
    """The items a batch action applies to. All of them change, or none."""

    ids: list[int] = Field(min_length=1, max_length=1000)
