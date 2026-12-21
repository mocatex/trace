from datetime import date

import pytest

from trace_app.domain.terms import suggest_terms, term_start


@pytest.mark.parametrize(
    argnames=("today", "expected"),
    argvalues=[
        (date(year=2026, month=12, day=21), ["2026/27", "HS26", "FS27", "2027/28"]),
        (date(year=2027, month=1, day=31), ["2026/27", "HS26", "FS27", "2027/28"]),  # Jan: still HS
        (date(year=2027, month=2, day=1), ["2026/27", "FS27", "HS27", "2027/28"]),
        (date(year=2027, month=7, day=31), ["2026/27", "FS27", "HS27", "2027/28"]),
        (date(year=2027, month=8, day=1), ["2027/28", "HS27", "FS28", "2028/29"]),
        (date(year=2099, month=9, day=1), ["2099/00", "HS99", "FS00", "2100/01"]),
    ],
)
def test_suggested_terms(today: date, expected: list[str]) -> None:
    assert suggest_terms(today) == expected


def test_term_start_of_recognized_terms() -> None:
    assert term_start(term="2026/27") == date(year=2026, month=8, day=1)
    assert term_start(term="HS26") == date(year=2026, month=8, day=1)
    assert term_start(term=" fs27 ") == date(year=2027, month=2, day=1)


def test_other_terms_have_no_start() -> None:
    assert term_start(term="Sommerkurs") is None
