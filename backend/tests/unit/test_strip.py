import pytest

from trace_app.domain.strip import (
    Strip,
    StripError,
    StripPage,
    changed_pages,
    check_strip,
    copies_of,
)


def strip(copies: list[int | None], pages: list[tuple[int, int | None]], turn: int = 0) -> Strip:
    """`pages`: (page id, copy index or None) in strip order."""
    return Strip(
        copies=tuple(copies),
        pages=tuple(StripPage(id=id_, rotation=turn, copy=copy) for id_, copy in pages),
    )


# Two copies of three pages; page 4 (empty back) is set aside between them.
STORED_PAGES: list[tuple[int, int | None]] = [
    (1, 0),
    (2, 0),
    (3, 0),
    (4, None),
    (5, 1),
    (6, 1),
    (7, 1),
]
STORED = strip([10, 11], STORED_PAGES)
PAGES: set[int] = {1, 2, 3, 4, 5, 6, 7}


def test_the_stored_strip_is_valid() -> None:
    check_strip(STORED, page_ids=PAGES)
    assert copies_of(STORED) == [(1, 2, 3), (5, 6, 7)]


def test_a_set_aside_page_may_lie_inside_a_copy() -> None:
    inside = strip([10], [(1, 0), (4, None), (2, 0)])
    check_strip(inside, page_ids={1, 2, 4})


@pytest.mark.parametrize(
    "pages",
    [
        [(1, 0), (2, 0)],  # pages missing: an upload was added meanwhile
        [(1, 0), (1, 0), (2, 0), (3, 0), (4, None), (5, 1), (6, 1), (7, 1)],
        [(1, 0), (2, 0), (3, 0), (4, None), (5, 1), (6, 1), (7, 1), (8, 1)],
    ],
)
def test_other_pages_than_stored_mean_reload(pages: list[tuple[int, int | None]]) -> None:
    with pytest.raises(StripError) as error:
        check_strip(strip([10, 11], pages), page_ids=PAGES)
    assert error.value.code == "strip_changed"


def test_a_copy_deleted_meanwhile_is_allowed_but_not_twice() -> None:
    check_strip(strip([10, 99], [(i, c) for i, c in STORED_PAGES]), page_ids=PAGES)
    with pytest.raises(StripError) as error:
        check_strip(strip([10, 10], [(i, c) for i, c in STORED_PAGES]), page_ids=PAGES)
    assert error.value.code == "strip_invalid"


@pytest.mark.parametrize(
    "pages",
    [
        [(1, 0), (2, 1), (3, 0), (4, None), (5, 1), (6, 1), (7, 1)],  # copy 0 in two pieces
        [(1, 1), (2, 1), (3, 1), (4, None), (5, 0), (6, 0), (7, 0)],  # copies out of order
        [(1, 0), (2, 0), (3, 0), (4, None), (5, 0), (6, 0), (7, 0)],  # copy 1 has no page
        [(1, 0), (2, 0), (3, 0), (4, None), (5, 2), (6, 2), (7, 2)],  # no copy 2
    ],
)
def test_each_copy_is_one_piece_in_order_with_a_page(pages: list[tuple[int, int | None]]) -> None:
    with pytest.raises(StripError) as error:
        check_strip(strip([10, 11], pages), page_ids=PAGES)
    assert error.value.code == "strip_invalid"


def test_pages_turn_by_quarter_turns_only() -> None:
    with pytest.raises(StripError) as error:
        check_strip(strip([10], [(1, 0)], turn=45), page_ids={1})
    assert error.value.code == "strip_invalid"


BEFORE: dict[int | None, tuple[int, ...]] = {10: (1, 2, 3), 11: (5, 6, 7)}


def test_turning_changes_no_copy() -> None:
    turned = strip([10, 11], [(1, 0), (2, 0), (3, 0), (4, None), (5, 1), (6, 1), (7, 1)], 180)
    assert changed_pages(BEFORE, turned, set_aside_before={4}) == set()


def test_cutting_a_copy_changes_its_pages() -> None:
    cut = strip([10, None, 11], [(1, 0), (2, 1), (3, 1), (4, None), (5, 2), (6, 2), (7, 2)])
    assert changed_pages(BEFORE, cut, set_aside_before={4}) == {1, 2, 3}


def test_joining_changes_both_copies() -> None:
    joined = strip([10], [(1, 0), (2, 0), (3, 0), (4, None), (5, 0), (6, 0), (7, 0)])
    assert changed_pages(BEFORE, joined, set_aside_before={4}) == {1, 2, 3, 5, 6, 7}


def test_bringing_back_and_setting_aside_change_the_page_and_its_copy() -> None:
    brought_back = strip([10, 11], [(1, 0), (2, 0), (3, 0), (4, 0), (5, 1), (6, 1), (7, None)])
    assert changed_pages(BEFORE, brought_back, set_aside_before={4}) == {1, 2, 3, 4, 5, 6, 7}
