"""The teacher's note goes to the AI: which names of the class it contains."""

from trace_app.domain.teacher_notes import names_in

QUOTE: str = chr(0x2019)
"""The typographic apostrophe, as in O'Brien typed on a Mac."""

CLASS: list[tuple[str, str]] = [
    ("Keller", "Ben"),
    ("Müller-Lüdenscheidt", "Anna Lena"),
    (f"O{QUOTE}Brien", "Li"),
]


def test_finds_whole_names_of_the_class_case_ignored() -> None:
    assert names_in("keller schreibt 5, nicht 3", CLASS) == ["Keller"]
    assert names_in("Ben's answer: the unit is missing", CLASS) == ["Ben"]
    assert names_in("Lüdenscheidt und anna", CLASS) == ["Lüdenscheidt", "Anna"]
    assert names_in(f"o{QUOTE}brien wrote it twice", CLASS) == [f"O{QUOTE}Brien"]


def test_parts_of_words_and_short_names_are_not_names() -> None:
    assert names_in("Kellerraum, Benzin, Lineal", CLASS) == []
    assert names_in("x = 5, not 3; li = 4", CLASS) == []  # "Li" is too short to look for
    assert names_in("", CLASS) == []
