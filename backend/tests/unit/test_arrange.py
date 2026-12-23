"""Finding copies and upside-down pages in the made-up scan sets, compared with their manifests.

The pages are rendered small (thumbnail size) to keep this fast; the job uses the thumbnails
of its 200-dpi renders, which look the same at this size.
"""

import io

import numpy as np
import pypdfium2 as pdfium
import pytest
from PIL import Image

from tests.conftest import ScanSets
from trace_app.dev_scans import Manifest, Upload
from trace_app.ingestion import arrange, page_images
from trace_app.ingestion.arrange import Signature

STACKS: list[tuple[str, str]] = [
    ("messy", "messy.pdf"),
    ("duplex", "duplex.pdf"),
    ("variants", "variant-A.pdf"),
    ("variants", "variant-B.pdf"),
    ("mixed", "mixed.pdf"),
]


def thumbnails(path: object) -> list[bytes]:
    """Every page as a small WebP, like the job's thumbnails."""
    pdf = pdfium.PdfDocument(path)
    try:
        found: list[bytes] = []
        for page in pdf:
            image: object = page.render(
                scale=page_images.THUMBNAIL_SIZE[0] / page.get_width()
            ).to_pil()
            assert isinstance(image, Image.Image)
            buffer = io.BytesIO()
            image.convert(mode="L").save(fp=buffer, format="WEBP", quality=80)
            found.append(buffer.getvalue())
        return found
    finally:
        pdf.close()


def upload_of(manifest: Manifest, file: str) -> Upload:
    return next(upload for upload in manifest.uploads if upload.file == file)


def is_empty(thumbnail: bytes) -> bool:
    with Image.open(fp=io.BytesIO(initial_bytes=thumbnail)) as image:
        return page_images.ink_share(image) < page_images.EMPTY_INK


@pytest.mark.parametrize(argnames=("set_name", "file"), argvalues=STACKS)
def test_stacks_are_split_at_every_page_1_and_upside_down_pages_found(
    scan_sets: ScanSets, set_name: str, file: str
) -> None:
    folder, manifest = scan_sets(set_name)
    upload: Upload = upload_of(manifest, file)
    pages: list[bytes] = thumbnails(folder / file)
    live: list[int] = [index for index in range(len(pages)) if index not in upload.empty_pages]
    signatures: list[Signature] = [page_images.signature(pages[index]) for index in live]

    firsts: list[bool] | None = arrange.find_first_pages(signatures)

    assert firsts is not None
    copies: list[list[int]] = [[live[i] for i in copy] for copy in arrange.split_at(firsts)]
    assert copies == [[page.index for page in copy.pages] for copy in upload.copies]
    turned: set[int] = set()
    for place in range(max(len(copy) for copy in copies)):
        at: list[int] = [copy[place] for copy in copies if len(copy) > place]
        decided: list[bool] = arrange.pages_to_turn(
            undecided=[signatures[live.index(index)] for index in at], reference=[]
        )
        turned |= {index for index, turn in zip(at, decided, strict=True) if turn}
    assert turned == {
        page.index for copy in upload.copies for page in copy.pages if page.upside_down
    }


def test_empty_backs_of_a_duplex_scan_are_found(scan_sets: ScanSets) -> None:
    folder, manifest = scan_sets("duplex")
    pages: list[bytes] = thumbnails(folder / "duplex.pdf")

    empty: list[int] = [index for index, page in enumerate(pages) if is_empty(page)]

    assert empty == upload_of(manifest, "duplex.pdf").empty_pages


def test_single_copies_are_turned_by_comparing_them_with_each_other(scan_sets: ScanSets) -> None:
    folder, manifest = scan_sets("singles")
    copies: list[list[Signature]] = [
        [page_images.signature(page) for page in thumbnails(folder / upload.file)]
        for upload in manifest.uploads
    ]

    by_place: list[list[bool]] = [
        arrange.pages_to_turn([copy[place] for copy in copies], reference=[]) for place in range(3)
    ]
    turned: list[list[bool]] = [list(row) for row in zip(*by_place, strict=True)]

    assert turned == [
        [page.upside_down for page in upload.copies[0].pages] for upload in manifest.uploads
    ]


def test_one_copy_or_no_clear_page_1_gives_no_split() -> None:
    rng = np.random.default_rng(seed=1)
    noise: list[Signature] = [rng.random(size=(42, 30)).astype(np.float32) for _ in range(6)]

    assert arrange.find_first_pages([]) is None
    assert arrange.find_first_pages(noise[:1]) is None
    assert arrange.find_first_pages(noise) is None  # all pages equally unlike: no clear gap


def test_a_page_is_only_turned_with_a_majority_to_compare_with() -> None:
    page: Signature = np.arange(30 * 42, dtype=np.float32).reshape(42, 30)

    assert arrange.pages_to_turn([arrange.turned(page)], reference=[page]) == [False]
    assert arrange.pages_to_turn([arrange.turned(page)], reference=[page, page]) == [True]
    assert arrange.pages_to_turn([page, page, arrange.turned(page)], reference=[]) == [
        False,
        False,
        True,
    ]


def test_splitting_by_count_and_at_first_pages() -> None:
    assert arrange.split_by_count(count=7, per_copy=3) == [[0, 1, 2], [3, 4, 5], [6]]
    assert arrange.split_by_count(count=0, per_copy=3) == []
    assert arrange.split_at([True, False, True, False, False]) == [[0, 1], [2, 3, 4]]
    assert arrange.split_at([False, True]) == [[0], [1]]
