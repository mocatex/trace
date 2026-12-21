"""Terms of a course: a school year ("2026/27") or a semester ("HS26", "FS27").

Swiss calendar: the school year and the Herbstsemester (HS) start on 1 August, the
Frühjahrssemester (FS) on 1 February. A term can be any text; these rules only suggest
terms and sort the ones they recognize.
"""

import re
from datetime import date

SCHOOL_YEAR: re.Pattern[str] = re.compile(pattern=r"^(\d{4})/(\d{2})$")
SEMESTER: re.Pattern[str] = re.compile(pattern=r"^(HS|FS)(\d{2})$", flags=re.IGNORECASE)


def suggest_terms(today: date) -> list[str]:
    """Current school year, current semester, next semester, next school year."""
    year_start: int = today.year if today.month >= 8 else today.year - 1  # school year began then
    if today.month >= 8:
        current, following = f"HS{today.year % 100:02d}", f"FS{(today.year + 1) % 100:02d}"
    elif today.month >= 2:
        current, following = f"FS{today.year % 100:02d}", f"HS{today.year % 100:02d}"
    else:  # January still belongs to the Herbstsemester that began last August
        current, following = f"HS{(today.year - 1) % 100:02d}", f"FS{today.year % 100:02d}"
    return [_school_year(year_start), current, following, _school_year(start=year_start + 1)]


def term_start(term: str) -> date | None:
    """When a recognized term begins (for sorting, newest first); None for other text."""
    if match := SCHOOL_YEAR.match(string=term.strip()):
        return date(year=int(match.group(1)), month=8, day=1)
    if match := SEMESTER.match(string=term.strip()):
        year = 2000 + int(match.group(2))
        return (
            date(year, month=8, day=1)
            if match.group(1).upper() == "HS"
            else date(year, month=2, day=1)
        )
    return None


def _school_year(start: int) -> str:
    return f"{start}/{(start + 1) % 100:02d}"
