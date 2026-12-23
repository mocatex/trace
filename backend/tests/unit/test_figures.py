"""Figure names, how texts refer to figures, and which pictures TRACE takes."""

from io import BytesIO

import pytest
from PIL import Image

from tests.helpers import picture
from trace_app.domain.figures import (
    MAX_BYTES,
    ImageRejectedError,
    clean_name,
    free_name,
    inspect_image,
    name_from_file,
    rename_references,
    task_with_unplaced,
    valid_name,
)


@pytest.mark.parametrize(
    argnames=("file_name", "name"),
    argvalues=[
        ("ERD Bibliothek.png", "erd-bibliothek"),
        ("Übung_3 (neu).JPG", "uebung_3-neu"),
        ("Schaltplan.v2.webp", "schaltplan-v2"),
        ("Café.png", "cafe"),
        ("....png", "fig"),
        ("📈.png", "fig"),
        ("a" * 39 + " b.png", "a" * 39),
    ],
)
def test_names_come_from_the_file_name(file_name: str, name: str) -> None:
    assert name_from_file(file_name) == name


def test_names_are_lowercase_letters_digits_dash_and_underscore() -> None:
    assert clean_name(" ERD ") == "erd"
    assert all(valid_name(n) for n in ("erd", "erd-2", "a_b", "3d", "x" * 40))
    assert not any(valid_name(n) for n in ("", "-erd", "_erd", "er d", "ERD", "ä", "x" * 41))


def test_a_taken_name_gets_the_next_free_number() -> None:
    assert free_name("erd", taken=set()) == "erd"
    assert free_name("erd", taken={"erd"}) == "erd-2"
    assert free_name("erd", taken={"erd", "erd-2"}) == "erd-3"
    assert free_name("x" * 40, taken={"x" * 40}) == "x" * 38 + "-2"


def test_pasted_pictures_are_numbered_from_one() -> None:
    assert free_name("fig", taken=set()) == "fig-1"
    assert free_name("fig", taken={"fig-1", "fig-3"}) == "fig-2"


def test_renaming_changes_every_reference_and_nothing_else() -> None:
    text: str = (
        "![a](figure:ERD) und ![b](figure:erd2)\n"
        '![c](figure:erd "Titel") <figure:erd> figure:erd ![d](figure:erd-alt)'
    )
    assert rename_references(text, old="erd", new="er") == (
        "![a](figure:er) und ![b](figure:erd2)\n"
        '![c](figure:er "Titel") <figure:er> figure:er ![d](figure:erd-alt)'
    )


def test_unplaced_figures_come_at_the_end_of_the_task() -> None:
    assert task_with_unplaced(task="Text\n", unplaced=["a", "b"]) == (
        "Text\n\n![](figure:a)\n\n![](figure:b)"
    )
    assert task_with_unplaced(task="", unplaced=["a"]) == "![](figure:a)"
    assert task_with_unplaced(task="Text", unplaced=[]) == "Text"


@pytest.mark.parametrize(
    argnames=("image_format", "media_type", "extension"),
    argvalues=[
        ("PNG", "image/png", "png"),
        ("JPEG", "image/jpeg", "jpg"),
        ("WEBP", "image/webp", "webp"),
    ],
)
def test_png_jpeg_and_webp_are_taken(image_format: str, media_type: str, extension: str) -> None:
    info = inspect_image(data=picture(width=40, height=20, image_format=image_format))
    assert (info.media_type, info.extension, info.width, info.height, info.pixel_ratio) == (
        media_type,
        extension,
        40,
        20,
        1,
    )


def test_retina_screenshots_are_shown_at_half_their_pixel_size() -> None:
    assert inspect_image(data=picture(dpi=144)).pixel_ratio == 2
    assert inspect_image(data=picture(dpi=72)).pixel_ratio == 1
    assert inspect_image(data=picture(dpi=300)).pixel_ratio == 1


def _animated_webp() -> bytes:
    frames: list[Image.Image] = [
        Image.new(mode="RGB", size=(8, 8), color=c) for c in ("red", "blue")
    ]
    buffer = BytesIO()
    frames[0].save(fp=buffer, format="WEBP", save_all=True, append_images=frames[1:])
    return buffer.getvalue()


@pytest.mark.parametrize(
    argnames=("data", "code"),
    argvalues=[
        (picture(image_format="GIF"), "figure_format_not_supported"),
        (picture(image_format="BMP"), "figure_format_not_supported"),
        (_animated_webp(), "figure_format_not_supported"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "figure_unreadable"),
        (b"no picture at all", "figure_unreadable"),
        (picture()[:60], "figure_unreadable"),
        (picture(width=8001, height=1), "figure_too_large"),
        (b"\0" * (MAX_BYTES + 1), "figure_too_large"),
    ],
    ids=["gif", "bmp", "animated", "svg", "text", "cut-off", "too-wide", "too-many-bytes"],
)
def test_other_pictures_are_refused_with_a_reason(data: bytes, code: str) -> None:
    with pytest.raises(ImageRejectedError) as refused:
        inspect_image(data)
    assert refused.value.code == code
