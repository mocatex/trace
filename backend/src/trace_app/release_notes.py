"""Checks a release's tag, then prints what's new in it, for the release's page on GitHub.

Run by .github/workflows/release.yml:  uv run python -m trace_app.release_notes v0.2.0
It fails if the tag doesn't fit the version in pyproject.toml and package.json, or if
CHANGELOG.md says nothing about it. A test version (v0.2.0-rc.1) is checked as 0.2.0.
"""

import json
import sys
import tomllib
from pathlib import Path

from trace_app.config import PROJECT_DIR
from trace_app.domain.releases import Version, read_changelog


def notes_for(tag: str, project: Path) -> str:
    """ValueError says what to fix."""
    version: Version | None = Version.parse(tag)
    if version is None or tag != f"v{version}":
        raise ValueError(f"{tag} isn't a version tag like v0.2.0, or v0.2.0-rc.1 for a test")
    wanted: str = str(version.released_as)
    pyproject = tomllib.loads((project / "backend" / "pyproject.toml").read_text(encoding="utf-8"))
    package = json.loads((project / "frontend" / "package.json").read_text(encoding="utf-8"))
    for file, found in (
        ("backend/pyproject.toml", pyproject["project"]["version"]),
        ("frontend/package.json", package["version"]),
    ):
        if found != wanted:
            raise ValueError(f"The tag is {tag}, but {file} says version {found}")
    changelog: str = (project / "CHANGELOG.md").read_text(encoding="utf-8")
    for notes in read_changelog(changelog):
        if str(notes.version) == wanted and notes.text:
            return notes.text
    raise ValueError(f'CHANGELOG.md has no text under "## {wanted}"')


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m trace_app.release_notes v0.2.0")
    try:
        print(notes_for(sys.argv[1], PROJECT_DIR))
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
