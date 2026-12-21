"""Request and response shapes shared by several routers."""

from pydantic import BaseModel, Field


class IdsIn(BaseModel):
    """The items a batch action applies to. All of them change, or none."""

    ids: list[int] = Field(min_length=1, max_length=1000)
