"""The data folder as the teacher's computer knows it.

In Docker TRACE sees its data as /app/data. Where that is on the computer, and that TRACE's page
can open it there with trace:// links, says `launcher.json`, written by launcher/setup-link.
"""

from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from trace_app.storage.data_dir import DataDir


class DataFolder(BaseModel):
    system: Literal["mac", "windows", "linux"]
    path: str
    key: str = Field(pattern="^[0-9a-f]+$")
    """Its name in the links: several TRACEs can run on one computer, each with its folder."""
    can_update: bool = False
    """The computer also answers trace://update/<key> and trace://move/<key>: this TRACE is a
    release."""


def find(data_dir: DataDir) -> DataFolder | None:
    """None if links to the folder aren't set up on this computer."""
    try:
        return DataFolder.model_validate_json(data_dir.launcher.read_bytes())
    except OSError, ValidationError:
        return None
