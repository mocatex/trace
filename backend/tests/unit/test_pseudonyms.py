"""Pseudonyms: short, random, without look-alike characters, never twice."""

from collections.abc import Callable, Iterator
from itertools import cycle

from trace_app.domain.pseudonyms import ALPHABET, is_pseudonym, new_pseudonym, new_pseudonyms


def picker(characters: str) -> Callable[[str], str]:
    """Picks the given characters in turn, again and again: a predictable stand-in for
    `secrets.choice`."""
    turn: Iterator[str] = cycle(characters)
    return lambda _alphabet: next(turn)


def test_a_pseudonym_is_two_groups_of_four_without_look_alikes() -> None:
    assert not set("01ILO") & set(ALPHABET)
    assert len(ALPHABET) == 31
    pseudonym: str = new_pseudonym()
    assert is_pseudonym(pseudonym)
    assert len(pseudonym) == 9
    assert pseudonym[4] == "-"


def test_pseudonyms_are_random() -> None:
    assert len({new_pseudonym() for _ in range(1000)}) == 1000


def test_new_pseudonyms_skip_taken_ones_and_repeats() -> None:
    # The picker gives AAAA-AAAA twice, then BBBB-BBBB (taken), then CCCC-CCCC.
    found: list[str] = new_pseudonyms(
        2, taken={"BBBB-BBBB"}, choose=picker("A" * 16 + "B" * 8 + "C" * 8)
    )
    assert found == ["AAAA-AAAA", "CCCC-CCCC"]


def test_only_well_formed_pseudonyms_count() -> None:
    assert is_pseudonym("K7M2-Q9XD")
    for text in ("K7M2Q9XD", "k7m2-q9xd", "K7M2-Q9X0", "K7M2-Q9XDE", " K7M2-Q9XD", "ILO2-Q9XD"):
        assert not is_pseudonym(text), text
