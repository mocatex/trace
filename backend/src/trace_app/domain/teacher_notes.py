"""The teacher's note on an answer goes to the AI with the answer: it must never name a
student. Which names of the class a note contains."""

import re
from collections.abc import Iterable

MIN_NAME: int = 3
"""Shorter parts of a name ("Li", "Bo") are left out: they too often are ordinary words."""

_WORD = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*")


def _words(text: str) -> set[str]:
    """Each word, and its parts around an apostrophe ("Ben's" gives "ben's" and "ben")."""
    words: set[str] = set()
    for word in _WORD.findall(text):
        words.add(word.casefold())
        words.update(part.casefold() for part in re.split(r"['\u2019]", word))
    return words


def names_in(note: str, names: Iterable[tuple[str, str]]) -> list[str]:
    """The parts of the (last name, first name) pairs that appear in the note as whole words,
    case ignored, in the order given; e.g. "Keller" for "Keller wrote 5". Parts shorter than
    MIN_NAME are not looked for."""
    words: set[str] = _words(note)
    found: list[str] = []
    for last, first in names:
        for part in _WORD.findall(f"{last} {first}"):
            if len(part) >= MIN_NAME and part.casefold() in words and part not in found:
                found.append(part)
    return found
