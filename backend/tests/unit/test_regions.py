"""The rules of regions (domain/regions.py): rectangles on a page, pixels, margins, and which
regions apply to a copy."""

from typing import Literal

import pytest

from trace_app.domain.regions import (
    Area,
    Box,
    Rect,
    RegionOutsideError,
    answer_areas,
    areas_of_copy,
    margin_pixels,
    masks_on,
    name_boxes,
    pixel_box,
    shown_size,
    uncovered_pages,
)


def test_the_margin_is_5_mm_in_pixels_of_the_page() -> None:
    assert margin_pixels(dpi=200) == 39  # 5 / 25.4 * 200 = 39.4
    assert margin_pixels(dpi=150) == 30
    assert margin_pixels(dpi=200, mm=0) == 0


@pytest.mark.parametrize(
    ("x", "y", "width", "height"),
    [
        (-0.01, 0.1, 0.2, 0.2),  # left of the page
        (0.9, 0.1, 0.2, 0.2),  # over the right edge
        (0.1, 0.95, 0.2, 0.1),  # over the bottom
        (0.1, 0.1, 0, 0.2),  # no width
        (0.1, 0.1, 0.2, -0.1),  # negative height
    ],
)
def test_a_rect_lies_on_the_page_and_has_an_area(
    x: float, y: float, width: float, height: float
) -> None:
    with pytest.raises(RegionOutsideError):
        Rect(x=x, y=y, width=width, height=height)


def test_a_rect_ending_at_the_edge_survives_rounding() -> None:
    assert Rect(x=0.7, y=0.3, width=0.3000000001, height=0.7).x == 0.7


def test_clamped_keeps_the_part_on_the_page() -> None:
    clamped = Rect.clamped(x=-0.1, y=0.8, width=0.5, height=0.5)
    assert (clamped.x, clamped.y, clamped.width) == (0, 0.8, 0.4)
    assert clamped.height == pytest.approx(0.2)
    with pytest.raises(RegionOutsideError):
        Rect.clamped(x=1.2, y=0.1, width=0.3, height=0.3)  # nothing of it on the page


def test_pixel_box_grows_by_the_margin_and_keeps_partly_covered_pixels() -> None:
    rect = Rect(x=0.1, y=0.2, width=0.5, height=0.25)
    assert pixel_box(rect, width=1000, height=2000) == Box(100, 400, 600, 900)
    assert pixel_box(rect, width=1000, height=2000, margin=10) == Box(90, 390, 610, 910)
    # 100.5 to 200.5 pixels: both half-covered pixels belong to it.
    assert pixel_box(Rect(x=0.1005, y=0, width=0.1, height=0.1), width=1000, height=1000) == Box(
        100, 0, 201, 100
    )


def test_pixel_box_stays_on_the_page() -> None:
    corner = Rect(x=0, y=0.95, width=0.1, height=0.05)
    assert pixel_box(corner, width=1000, height=2000, margin=39) == Box(0, 1861, 139, 2000)


def test_a_page_on_its_side_swaps_width_and_height() -> None:
    assert shown_size(width=1654, height=2339, rotation=0) == (1654, 2339)
    assert shown_size(width=1654, height=2339, rotation=90) == (2339, 1654)
    assert shown_size(width=1654, height=2339, rotation=180) == (1654, 2339)
    assert shown_size(width=1654, height=2339, rotation=270) == (2339, 1654)


def test_box_intersection() -> None:
    box = Box(10, 10, 50, 50)
    assert box.intersection(Box(40, 0, 100, 20)) == Box(40, 10, 50, 20)
    assert box.intersection(Box(50, 10, 60, 50)) is None  # only touching: no pixel in common
    assert box.moved(dx=-10, dy=5) == Box(0, 15, 40, 55)


def area(
    id: int,
    kind: Literal["answer", "mask", "name"] = "answer",
    exercise_id: int | None = 1,
    page: int = 1,
    y: float = 0.1,
    replaces_id: int | None = None,
) -> Area:
    return Area(
        id=id,
        kind=kind,
        exercise_id=exercise_id if kind == "answer" else None,
        page=page,
        rect=Rect(x=0.1, y=y, width=0.5, height=0.2),
        replaces_id=replaces_id,
    )


def test_a_copy_gets_the_template_with_its_own_replacements_and_extras() -> None:
    template: list[Area] = [
        area(1, exercise_id=1, page=1),
        area(2, kind="mask", page=1),
        area(3, exercise_id=2, page=2),
    ]
    own: list[Area] = [
        area(10, exercise_id=2, page=2, y=0.15, replaces_id=3),  # this scan sits lower
        area(11, exercise_id=2, page=4),  # the answer goes on on an extra sheet
    ]
    assert [a.id for a in areas_of_copy(template, own)] == [1, 2, 10, 11]
    assert [a.id for a in areas_of_copy(template, [])] == [1, 2, 3]


def test_an_answer_is_read_page_by_page_from_the_top() -> None:
    areas: list[Area] = [
        area(1, exercise_id=2, page=4),
        area(2, exercise_id=2, page=2, y=0.6),
        area(3, exercise_id=1, page=1),
        area(4, exercise_id=2, page=2, y=0.1),
        area(5, kind="mask", page=2),
    ]
    assert [a.id for a in answer_areas(areas, exercise_id=2)] == [4, 2, 1]
    assert answer_areas(areas, exercise_id=9) == []


def test_masks_on_a_page_with_the_name_box_hidden_like_a_mask() -> None:
    areas: list[Area] = [
        area(1, kind="mask", page=1),
        area(2, page=1),
        area(3, kind="mask", page=2),
        area(4, kind="name", page=1, y=0.05),
    ]
    assert masks_on(areas, page=1) == [areas[0].rect, areas[3].rect]
    assert masks_on(areas, page=3) == []
    assert name_boxes(areas) == [areas[3]]


def test_only_pages_after_the_printed_ones_without_an_answer_are_uncovered() -> None:
    rect = Rect(x=0.1, y=0.1, width=0.5, height=0.5)

    def on(page: int, kind: Literal["answer", "mask"] = "answer") -> Area:
        return Area(
            id=page, kind=kind, exercise_id=1 if kind == "answer" else None, page=page, rect=rect
        )

    assert uncovered_pages([on(1), on(2), on(3)], pages=4, printed=3) == [4]  # an extra sheet
    assert uncovered_pages([on(1), on(3), on(4)], pages=4, printed=3) == []  # page 2: a cover
    assert uncovered_pages([on(1), on(4, "mask")], pages=5, printed=3) == [4, 5]  # a mask: no
    assert uncovered_pages([on(1)], pages=2, printed=None) == []
