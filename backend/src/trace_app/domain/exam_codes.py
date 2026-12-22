"""Exam codes: printed in the page markers (`TRACE1:<code>:<page>`, see latex-markers.md),
so scanned pages find their exam form.

A class exam's form uses the exam code itself; variants add their label ("M319-INF23A-01-A").
Codes are stored in capitals and are unique among all marker codes in TRACE.
"""

import re
import unicodedata
from collections.abc import Collection

MAX_LENGTH: int = 20
"""For the whole marker code, variant suffix included (see latex-markers.md)."""

VARIANT_SUFFIX_LENGTH: int = 2
""""-A" … "-Z"."""

PATTERN: re.Pattern[str] = re.compile(pattern=r"^[A-Z0-9]+(?:-[A-Z0-9]+)*$")
"""Capital letters and digits in groups separated by single hyphens."""

VARIANT_LABELS: str = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class ExamCodeError(ValueError):
    """The code can't be used; the message says why."""


def check_code(code: str, variants: bool) -> str:
    """The code in capitals, or ExamCodeError. With `variants`, room is left for "-A"."""
    code = code.strip().upper()
    if not PATTERN.fullmatch(string=code):
        raise ExamCodeError("Use letters, digits and single hyphens only, e.g. M319-INF23A-01")
    longest: int = len(code) + (VARIANT_SUFFIX_LENGTH if variants else 0)
    if longest > MAX_LENGTH:
        limit: int = MAX_LENGTH - (VARIANT_SUFFIX_LENGTH if variants else 0)
        raise ExamCodeError(f"At most {limit} characters")
    return code


def marker_code(exam_code: str, variant: str | None) -> str:
    """What the page markers of a form contain: the exam code, plus "-A" for variant A."""
    return exam_code if variant is None else f"{exam_code}-{variant}"


def next_variant(existing: Collection[str]) -> str:
    """The first unused letter: A, B, C, …"""
    for label in VARIANT_LABELS:
        if label not in existing:
            return label
    raise ExamCodeError("An exam has at most 26 variants")


def suggest_code(module_code: str, class_name: str, start: int, taken: Collection[str]) -> str:
    """Module, class and a running number, e.g. "M319-INF23A-01"; the first free number
    from `start` (the course's exam count + 1). Short enough for variants."""
    base: str = f"{_code_part(text=module_code, length=6)}-{_code_part(text=class_name, length=8)}"
    number: int = start
    while (code := f"{base}-{number:02d}") in taken:
        number += 1
    return code


def _code_part(text: str, length: int) -> str:
    """Capitals and digits only ("m.319" → "M319", "Bü 3" → "BU3"), cut to `length`."""
    ascii_text: str = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    kept: str = re.sub(pattern=r"[^A-Z0-9]", repl="", string=ascii_text.upper())
    return (kept or "X")[:length]
