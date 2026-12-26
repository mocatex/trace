"""App settings, read from environment variables that start with TRACE_."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_DATA_DIR = Path(__file__).resolve().parents[3] / "data-dev"
"""data-dev/ at the project root. The Docker image sets TRACE_DATA_DIR=/app/data instead."""

type GraderBackendName = Literal["fake", "cli", "api"]


class Settings(BaseSettings):
    """Everything TRACE reads from the environment at startup.

    Each field maps to a variable with the TRACE_ prefix,
    e.g. `grader_backend` to TRACE_GRADER_BACKEND.
    """

    model_config = SettingsConfigDict(env_prefix="TRACE_")

    grader_backend: GraderBackendName = "fake"
    """Which LLM backend grades. `fake` makes no LLM calls -> safe default."""

    data_dir: Path = DEV_DATA_DIR
    """Database, scans, reports, ... (build plan §3.6)."""

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    claude_version: str | None = None
    """Claude Code version pinned in the Docker image. Unset when TRACE runs natively:
    TRACE then never runs the laptop's own Claude Code."""

    frontend_dir: Path | None = None
    """Built frontend to serve (set in compose.yaml). Unset in development, where Vite serves it."""

    name_reader: bool = True
    """Read the handwritten names on the copies, on this computer, to suggest each copy's
    student (Students step). Downloads the model (about 88 MB) on first use. Tests turn it
    off; so can a school without internet access (students are then picked by hand)."""

    run_jobs: bool = True
    """Run background jobs (worker thread). Tests turn it off and run jobs themselves."""

    dev_tools: bool | None = None
    """Developer helpers, e.g. a slow demo job to try pausing (`/api/dev/...`). Unset: on with
    the development data folder (data-dev/), off with any other, e.g. in the Docker image."""

    @property
    def dev_tools_on(self) -> bool:
        if self.dev_tools is not None:
            return self.dev_tools
        return self.data_dir.resolve() == DEV_DATA_DIR.resolve()
