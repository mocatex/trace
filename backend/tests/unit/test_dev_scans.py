"""The made-up test scans (trace_app.dev_scans): what each set holds, and how its pages look.

Most tests check the plans and manifests, which need no drawing. Only the three
single-student PDFs are drawn and written (about a second).
"""

import json
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import pytest
from PIL import Image

from trace_app import dev_scans
from trace_app.dev_scans import BLANK, CLASS_EXAM, PRINTS, Copy, Manifest, SetPlan

SMALL: tuple[int, int] = (124, 175)
"""Size for comparing whole pages: a tenth of 150 DPI."""


def _plans() -> dict[str, SetPlan]:
    return {plan.name: plan for plan in dev_scans.plan_sets()}


def _manifests() -> dict[str, Manifest]:
    return {name: dev_scans.manifest(plan) for name, plan in _plans().items()}


def _dark_pixels(image: Image.Image, box: tuple[int, int, int, int]) -> int:
    """Pixels inside `box` dark enough to be ink."""
    return int((np.asarray(image.crop(box)) < 128).sum())


def test_each_form_has_a_name_and_a_class_field_and_an_answer_box_per_exercise() -> None:
    for exam in PRINTS:
        fields = dev_scans.layout(exam)
        assert [(f.kind, f.page, f.label) for f in fields] == [
            ("name", 1, "name"),
            ("class", 1, "class"),
            ("answer", 1, "1"),
            ("answer", 2, "2"),
            ("answer", 3, "3"),
        ]
        for f in fields:  # inside the A4 page
            assert 0 < f.x < f.x + f.w <= 210
            assert 0 < f.y < f.y + f.h <= 297


def test_every_page_of_an_upload_is_listed_once() -> None:
    for manifest in _manifests().values():
        for upload in manifest.uploads:
            listed = [page.index for c in upload.copies for page in c.pages] + upload.empty_pages
            assert sorted(listed) == list(range(upload.page_count)), upload.file


def test_the_clean_stack_has_one_upright_copy_per_active_student() -> None:
    clean = _manifests()["clean"]
    (upload,) = clean.uploads
    assert (len(upload.copies), upload.page_count) == (11, 33)
    assert [page.exam_page for c in upload.copies for page in c.pages] == [1, 2, 3] * 11
    assert not any(page.upside_down for c in upload.copies for page in c.pages)
    assert clean.absent == []
    assert "Frei" not in {c.student.last_name for c in upload.copies}  # left the class


def test_the_messy_stack_has_each_problem_once() -> None:
    messy = _manifests()["messy"]
    (upload,) = messy.uploads
    copies = upload.copies
    assert (len(copies), upload.page_count, len(messy.absent)) == (10, 31, 1)
    upside_down = [[p.exam_page for p in c.pages if p.upside_down] for c in copies]
    assert sorted(pages for pages in upside_down if pages) == [[1, 2, 3], [2]]
    (extra,) = [c for c in copies if c.extra_sheet]
    assert [page.exam_page for page in extra.pages] == [1, 2, 3, None]
    blank = sorted(label for c in copies for label, kind in c.answers.items() if kind == BLANK)
    assert blank == ["2", "3", "3"]
    assert [c.crossed_out for c in copies if c.crossed_out] == [["1"]]


def test_variant_stacks_hold_one_variant_each_and_the_mixed_stack_both() -> None:
    manifests = _manifests()
    a, b = manifests["variants"].uploads
    assert (a.variant, b.variant) == ("A", "B")
    assert {c.variant for c in a.copies} == {"A"}
    assert {c.variant for c in b.copies} == {"B"}
    assert len(a.copies) + len(b.copies) == 8
    (mixed,) = manifests["mixed"].uploads
    assert mixed.variant == "mixed"
    assert sorted(c.variant or "" for c in mixed.copies) == ["A"] * 4 + ["B"] * 4


def test_a_duplex_scan_has_an_empty_back_after_every_page() -> None:
    (upload,) = _manifests()["duplex"].uploads
    assert upload.page_count == 66
    assert upload.empty_pages == list(range(1, 66, 2))


def test_names_are_written_in_different_ways() -> None:
    copies = _manifests()["clean"].uploads[0].copies
    written: dict[str, str] = {c.student.last_name: c.name_written for c in copies}
    assert written["Müller"] == "Anna Müller"
    assert written["Ärni"] == "Zoe Aerni"  # umlaut spelled out
    assert written["Schneider"] == "Lea Schnieder"  # a typo
    assert written["Meier"] == "Meier Mia"  # last name first


def test_a_blank_answer_has_no_ink_and_a_written_one_has() -> None:
    messy: SetPlan = _plans()["messy"]
    copy: Copy = next(c for c in messy.files[0].copies if c.answers["2"] == BLANK)
    pages: list[Image.Image] = dev_scans.write_copy(copy)
    rng = np.random.default_rng(1)
    for box in dev_scans.layout(copy.exam):
        if box.kind != "answer":
            continue
        left, top, right, bottom = box.pixels()
        inside = (left + 30, top + 30, right - 30, bottom - 30)  # clear of the frame
        ink: int = _dark_pixels(dev_scans.scan(pages[box.page - 1], rng), inside)
        if copy.answers[box.label] == BLANK:
            assert ink == 0, box.label
        else:
            assert ink > 500, box.label


def test_an_empty_back_has_no_ink() -> None:
    copy: Copy = _plans()["clean"].files[0].copies[0]
    back: Image.Image = dev_scans.empty_back(
        dev_scans.write_copy(copy)[0], np.random.default_rng(1)
    )
    assert _dark_pixels(back, (0, 0, back.width, back.height)) == 0


@pytest.fixture(scope="module")
def singles(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Manifest]:
    out: Path = tmp_path_factory.mktemp("scans")
    return out / "singles", dev_scans.make_sets(out, only={"singles"})["singles"]


def _render(path: Path) -> list[Image.Image]:
    pdf = pdfium.PdfDocument(path)
    try:
        pages: list[Image.Image] = []
        for page in pdf:
            image = page.render(scale=0.25, grayscale=True).to_pil()
            assert isinstance(image, Image.Image)
            pages.append(image.convert("L"))
        return pages
    finally:
        pdf.close()


def test_scans_are_a4_pages_of_grey_jpeg_at_150_dpi(singles: tuple[Path, Manifest]) -> None:
    folder, manifest = singles
    assert [upload.file for upload in manifest.uploads] == [
        "Mueller_Anna.pdf",
        "Keller_Ben.pdf",
        "Schneider_Lea.pdf",
    ]
    for upload in manifest.uploads:
        pdf = pdfium.PdfDocument(folder / upload.file)
        try:
            assert len(pdf) == upload.page_count == 3
            width, height = pdf[0].get_size()
            assert (round(width), round(height)) == (596, 842)  # A4 in points
            (image,) = list(pdf[0].get_objects())
            assert isinstance(image, pdfium.PdfImage)
            assert image.get_px_size() == (1241, 1754)  # A4 at 150 DPI
            assert image.get_filters() == ["DCTDecode"]  # JPEG
        finally:
            pdf.close()
    saved = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert saved["set"] == "singles"
    assert len(saved["uploads"]) == 3


def test_pages_are_upside_down_where_the_manifest_says(singles: tuple[Path, Manifest]) -> None:
    folder, manifest = singles
    printed: list[np.ndarray] = [
        np.asarray(page.resize(SMALL), dtype=np.float32)
        for page in dev_scans.blank_pages(CLASS_EXAM)
    ]
    turned: int = 0
    for upload in manifest.uploads:
        scans: list[Image.Image] = _render(folder / upload.file)
        for entry in upload.copies[0].pages:
            assert entry.exam_page is not None
            scanned = np.asarray(scans[entry.index].resize(SMALL), dtype=np.float32)
            upright: np.ndarray = printed[entry.exam_page - 1]
            as_printed = float(np.abs(scanned - upright).mean())
            as_turned = float(np.abs(scanned - upright[::-1, ::-1]).mean())
            looks_upright: bool = as_printed < as_turned
            assert looks_upright != entry.upside_down, (upload.file, entry.index)
            turned += entry.upside_down
    assert turned == 1


def test_the_same_bytes_on_every_run(singles: tuple[Path, Manifest], tmp_path: Path) -> None:
    folder, manifest = singles
    dev_scans.make_sets(tmp_path, only={"singles"})
    for name in [upload.file for upload in manifest.uploads] + ["manifest.json"]:
        assert (tmp_path / "singles" / name).read_bytes() == (folder / name).read_bytes(), name
