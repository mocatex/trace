"""Rules for names of students and classes."""

import unicodedata


def clean(text: str) -> str:
    """Trim and collapse whitespace: "  Müller   Anna " -> "Müller Anna"."""
    return " ".join(text.split())


def fold(text: str) -> str:
    """For comparing and sorting: case and accents ignored, so "Müller" == "muller" and
    "Ä" sorts with "A" (not after "Z")."""
    decomposed: str = unicodedata.normalize("NFKD", clean(text))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def student_key(last_name: str, first_name: str) -> tuple[str, str]:
    """Two students with the same key count as the same person; also the sort order."""
    return (fold(text=last_name), fold(text=first_name))
