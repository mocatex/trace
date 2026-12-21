"""App settings, read from environment variables that start with TRACE_."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

type GraderBackendName = Literal["fake", "cli", "api"]


class Settings(BaseSettings):
    """Everything TRACE reads from the environment at startup.

    Each field maps to a variable with the TRACE_ prefix,
    e.g. `grader_backend` to TRACE_GRADER_BACKEND.
    """

    model_config = SettingsConfigDict(env_prefix="TRACE_")

    grader_backend: GraderBackendName = "fake"
    """Which LLM backend grades. `fake` makes no LLM calls -> safe default."""

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    claude_version: str | None = None
    """Claude Code version pinned in the Docker image. Unset when TRACE runs natively:
    TRACE then never runs the laptop's own Claude Code."""

    frontend_dir: Path | None = None
    """Built frontend to serve (set in compose.yaml). Unset in development, where Vite serves it."""
