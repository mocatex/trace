import json
from pathlib import Path

import pytest

from trace_app.config import PROJECT_DIR
from trace_app.domain.releases import Version, read_changelog
from trace_app.release_notes import notes_for


def test_versions_are_ordered_by_number_and_test_versions_come_before_theirs() -> None:
    texts: list[str] = ["0.9.0", "0.10.0-rc.1", "0.10.0-rc.2", "0.10.0", "1.0.0"]
    versions: list[Version | None] = [Version.parse(text) for text in reversed(texts)]
    assert [str(v) for v in sorted(v for v in versions if v is not None)] == texts
    assert Version.parse("v1.2.3") == Version(1, 2, 3)


@pytest.mark.parametrize(
    "text", ["1.2", "1.2.3.4", "1.2.3-beta", "1.2.3\n", "latest", "", "\u0661.2.3"]
)
def test_other_texts_are_no_versions(text: str) -> None:
    assert Version.parse(text) is None


def test_the_changelog_is_read_by_version() -> None:
    text = "# News\n\nAbout.\n\n## 0.2.0\n\n- Two\n\n### More\n\n## Soon\n- x\n\n## 0.1.0\n- One\n"
    notes = read_changelog(text)
    assert [(str(n.version), n.text) for n in notes] == [
        ("0.2.0", "- Two\n\n### More"),
        ("0.1.0", "- One"),
    ]


def project(folder: Path, backend: str = "0.2.0", frontend: str = "0.2.0") -> Path:
    (folder / "backend").mkdir()
    (folder / "frontend").mkdir()
    (folder / "backend" / "pyproject.toml").write_text(f'[project]\nversion = "{backend}"\n')
    (folder / "frontend" / "package.json").write_text(json.dumps({"version": frontend}))
    (folder / "CHANGELOG.md").write_text("# Changelog\n\n## 0.2.0\n\n- New\n\n## 0.1.0\n")
    return folder


def test_a_release_takes_its_text_from_the_changelog(tmp_path: Path) -> None:
    folder: Path = project(tmp_path)
    assert notes_for("v0.2.0", folder) == "- New"
    assert notes_for("v0.2.0-rc.1", folder) == "- New"


@pytest.mark.parametrize(
    ("tag", "backend", "frontend", "problem"),
    [
        ("0.2.0", "0.2.0", "0.2.0", "isn't a version tag"),
        ("v0.2", "0.2.0", "0.2.0", "isn't a version tag"),
        ("v0.3.0", "0.2.0", "0.2.0", "pyproject.toml says version 0.2.0"),
        ("v0.2.0", "0.2.0", "0.1.0", "package.json says version 0.1.0"),
        ("v0.1.0", "0.1.0", "0.1.0", 'no text under "## 0.1.0"'),
    ],
)
def test_a_release_that_does_not_fit_is_refused(
    tmp_path: Path, tag: str, backend: str, frontend: str, problem: str
) -> None:
    with pytest.raises(ValueError, match=problem):
        notes_for(tag, project(tmp_path, backend, frontend))


def test_the_version_in_the_code_can_be_released() -> None:
    package = json.loads((PROJECT_DIR / "frontend" / "package.json").read_text())
    assert notes_for(f"v{package['version']}", PROJECT_DIR)
