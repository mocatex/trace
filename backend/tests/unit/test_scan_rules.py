"""The checks shown with the copies (domain/scans.py)."""

from trace_app.domain.scans import CopyPages, ScanWarning, WarningCode, warnings


def copies(*pages: int) -> list[CopyPages]:
    return [CopyPages(id=index + 1, pages=count) for index, count in enumerate(pages)]


def test_no_copies_no_warnings() -> None:
    assert warnings(copies=[], pages_per_copy=3, students=20) == []


def test_copies_with_another_page_count_are_named() -> None:
    assert warnings(copies=copies(3, 4, 3, 2), pages_per_copy=3, students=4) == [
        ScanWarning(code=WarningCode.COPY_PAGE_COUNT, ids=(2, 4))
    ]


def test_fewer_or_more_copies_than_students() -> None:
    assert warnings(copies=copies(3, 3), pages_per_copy=3, students=5) == [
        ScanWarning(code=WarningCode.FEWER_COPIES, count=3)
    ]
    assert warnings(copies=copies(3, 3, 3), pages_per_copy=None, students=2) == [
        ScanWarning(code=WarningCode.MORE_COPIES, count=1)
    ]
    assert warnings(copies=copies(3, 3), pages_per_copy=3, students=2) == []
