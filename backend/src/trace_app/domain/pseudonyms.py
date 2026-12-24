"""Pseudonyms: the only name an answer has in an AI request.

Each answer sheet gets its own random pseudonym, so the AI provider can't link one student's
answers across exercises (spec §4.4). It's short, so the AI repeats it exactly: 8 characters
in two groups, e.g. "K7M2-Q9XD", without characters that look alike (0/O, 1/I/L): 31 kinds of
character, 31⁸ ≈ 850 billion pseudonyms. The database keeps every pseudonym unique.
"""

import re
import secrets
from collections.abc import Callable, Container
from typing import Final

ALPHABET: Final[str] = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
"""Digits 2 to 9 and capitals without I, L and O."""
_GROUP: Final[int] = 4
PATTERN: Final[re.Pattern[str]] = re.compile(rf"[{ALPHABET}]{{{_GROUP}}}-[{ALPHABET}]{{{_GROUP}}}")


def new_pseudonym(choose: Callable[[str], str] = secrets.choice) -> str:
    """A random pseudonym, e.g. "K7M2-Q9XD" (`choose` picks one character; tests pass their
    own)."""

    def group() -> str:
        return "".join(choose(ALPHABET) for _ in range(_GROUP))

    return f"{group()}-{group()}"


def new_pseudonyms(
    count: int, taken: Container[str], choose: Callable[[str], str] = secrets.choice
) -> list[str]:
    """`count` new pseudonyms, none of them `taken` and none twice."""
    found: list[str] = []
    while len(found) < count:
        pseudonym: str = new_pseudonym(choose)
        if pseudonym not in taken and pseudonym not in found:
            found.append(pseudonym)
    return found


def is_pseudonym(text: str) -> bool:
    return PATTERN.fullmatch(text) is not None
