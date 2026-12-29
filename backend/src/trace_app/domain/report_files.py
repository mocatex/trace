"""What a student's report file is called (spec §4.7): the full name first, so the files sort by
name and it's clear who gets which. Plain ASCII, as the files travel through Teams and zips."""

import re
import unicodedata
from collections.abc import Collection
from typing import Final, Literal

from trace_app.domain.exam_settings import Language

_SPELLED_OUT: Final[dict[int, str]] = str.maketrans(
    {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss", "ø": "o"}
    | {"Ø": "O", "æ": "ae", "Æ": "Ae", "đ": "d", "Đ": "D", "ł": "l", "Ł": "L"}
)
type ReportKind = Literal["provisional", "final"]

SUFFIX: Final[dict[ReportKind, dict[Language, str]]] = {
    "provisional": {"de": "provisorisch", "en": "provisional"},
    "final": {"de": "final", "en": "final"},
}


def ascii_name(name: str) -> str:
    """ "Müller" is "Mueller", "da Silva" is "da-Silva", "Zoë" is "Zoe"."""
    spelled: str = unicodedata.normalize("NFC", name).translate(_SPELLED_OUT)
    plain: str = unicodedata.normalize("NFKD", spelled).encode("ascii", "ignore").decode()
    return re.sub(r"[\s_-]+", "-", re.sub(r"[^\w\s-]", "", plain)).strip("-")


def report_file_name(
    last_name: str,
    first_name: str,
    exam_code: str,
    language: Language,
    taken: Collection[str],
    kind: ReportKind = "provisional",
) -> str:
    """ "Mueller_Anna_M319-INF23A-01_provisorisch.html"; a second one with the same name gets
    "Mueller_Anna_2_…". `taken`: the exam's other file names."""
    names: list[str] = [part for n in (last_name, first_name) if (part := ascii_name(n))]
    rest: str = f"{exam_code}_{SUFFIX[kind][language]}.html"
    used: set[str] = {name.casefold() for name in taken}  # as a Mac or Windows compares them
    number: int = 1
    while True:
        numbered: list[str] = [*names, str(number)] if number > 1 or not names else names
        name: str = "_".join([*numbered, rest])
        if name.casefold() not in used:
            return name
        number += 1
