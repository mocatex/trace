"""The Docker image must use the same tool versions as development (build plan §2)."""

import re
import tomllib
from pathlib import Path
from typing import Any

REPO: Path = Path(__file__).resolve().parents[3]


def dockerfile_args() -> dict[str, str]:
    """The `ARG NAME=value` defaults in the Dockerfile."""
    text: str = (REPO / "Dockerfile").read_text()
    return {m.group(1): m.group(2) for m in re.finditer(r"^ARG (\w+)=(\S+)$", text, re.MULTILINE)}


def test_tool_versions_match_mise() -> None:
    tools = tomllib.loads((REPO / "mise.toml").read_text())["tools"]
    args: dict[str, str] = dockerfile_args()

    assert args["NODE_VERSION"] == tools["node"]
    assert args["PNPM_VERSION"] == tools["pnpm"]
    assert args["UV_VERSION"] == tools["uv"]


def test_python_version_matches_pyproject() -> None:
    pyproject: dict[str, Any] = tomllib.loads((REPO / "backend" / "pyproject.toml").read_text())

    assert pyproject["project"]["requires-python"] == f">={dockerfile_args()['PYTHON_VERSION']}"
