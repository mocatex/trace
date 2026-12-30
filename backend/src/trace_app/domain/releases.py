"""TRACE's versions and what's new in them (CHANGELOG.md).

A version is 1.2.3, or 1.2.3-rc.1 for a test version ("release candidate") of it. The changelog
has a section per version, the newest first, under a heading with just the number: `## 1.2.3`.
"""

import re
from dataclasses import dataclass
from typing import Final, Self, override

_VERSION: Final[re.Pattern[str]] = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?", re.ASCII)
_HEADING: Final[re.Pattern[str]] = re.compile(r"^## +(.+?) *$", re.MULTILINE)


@dataclass(frozen=True, order=True)
class Version:
    """Compared field by field, so 1.2.0-rc.1 < 1.2.0-rc.2 < 1.2.0 < 1.10.0."""

    major: int
    minor: int
    patch: int
    final: bool = True
    candidate: int = 0

    @classmethod
    def parse(cls, text: str) -> Self | None:
        """None if it isn't a version of TRACE. A tag's "v" is accepted."""
        match: re.Match[str] | None = _VERSION.fullmatch(text)
        if match is None:
            return None
        major, minor, patch, candidate = match.groups()
        return cls(
            major=int(major),
            minor=int(minor),
            patch=int(patch),
            final=candidate is None,
            candidate=int(candidate or 0),
        )

    @property
    def released_as(self) -> Version:
        """The version a test version is for."""
        return Version(self.major, self.minor, self.patch)

    @override
    def __str__(self) -> str:
        number: str = f"{self.major}.{self.minor}.{self.patch}"
        return number if self.final else f"{number}-rc.{self.candidate}"


@dataclass(frozen=True)
class Notes:
    """What's new in one version, in Markdown."""

    version: Version
    text: str


def read_changelog(text: str) -> list[Notes]:
    """Its versions, in the file's order. Sections with another heading are left out."""
    headings: list[re.Match[str]] = list(_HEADING.finditer(text))
    ends: list[int] = [heading.start() for heading in headings[1:]] + [len(text)]
    notes: list[Notes] = []
    for heading, end in zip(headings, ends, strict=True):
        version: Version | None = Version.parse(heading[1])
        if version is not None:
            notes.append(Notes(version=version, text=text[heading.end() : end].strip()))
    return notes
