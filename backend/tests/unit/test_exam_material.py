"""Reading blank exam material for the AI import, and cutting figures out of a page."""

import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from trace_app.ingestion import exam_material
from trace_app.ingestion.exam_material import (
    Box,
    MaterialError,
    MaterialFile,
    check_file,
    cut_figure,
    file_kind,
    material_pages,
    read_docx,
    read_material,
)
from trace_app.storage.data_dir import DataDir
from trace_app.storage.import_files import remove_unused

EXAM: Path = Path(__file__).parents[1] / "fixtures" / "exams" / "test1.pdf"


def png_bytes(size: tuple[int, int] = (40, 30), colour: str = "red") -> bytes:
    buffer = BytesIO()
    Image.new(mode="RGB", size=size, color=colour).save(buffer, format="PNG")
    return buffer.getvalue()


def docx(path: Path, body: str, media: dict[str, bytes], rels: dict[str, str]) -> Path:
    """A minimal Word file: `body` inside <w:body>, pictures under word/media."""
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    a = "http://schemas.openxmlformats.org/drawingml/2006/main"
    r = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    document: str = (
        f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="{w}" xmlns:a="{a}" '
        f'xmlns:r="{r}"><w:body>{body}</w:body></w:document>'
    )
    relationships: str = (
        '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.'
        'openxmlformats.org/package/2006/relationships">'
        + "".join(f'<Relationship Id="{i}" Target="{t}" Type="x"/>' for i, t in rels.items())
        + "</Relationships>"
    )
    with zipfile.ZipFile(path, mode="w") as archive:
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", relationships)
        for name, data in media.items():
            archive.writestr(f"word/media/{name}", data)
    return path


def paragraph(text: str = "", picture: str | None = None) -> str:
    drawing: str = f'<w:drawing><a:blip r:embed="{picture}"/></w:drawing>'
    blip: str = "" if picture is None else f"<w:r>{drawing}</w:r>"
    return f"<w:p><w:r><w:t>{text}</w:t></w:r>{blip}</w:p>"


def test_file_kinds() -> None:
    assert [file_kind(n) for n in ("a.PDF", "b.jpeg", "c.tex", "d.md", "e.docx")] == [
        "pdf",
        "image",
        "text",
        "text",
        "docx",
    ]
    with pytest.raises(MaterialError) as caught:
        file_kind("exam.doc")
    assert caught.value.code == "import_file_kind"


def test_a_pdf_gives_its_pages_with_their_own_text() -> None:
    material = read_material([MaterialFile(path=EXAM, name="test1.pdf", kind="pdf")])
    assert [page.index for page in material.pages] == [0, 1, 2]
    assert "Aufgabe 1 · Variablen und Ausgabe (4 Punkte)" in material.pages[0].text
    assert "danach" in material.pages[0].text  # the line-break hyphen is taken out


def test_a_broken_pdf_is_refused(tmp_path: Path) -> None:
    broken: Path = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.7 not really")
    with pytest.raises(MaterialError) as caught:
        check_file(MaterialFile(path=broken, name="broken.pdf", kind="pdf"))
    assert caught.value.code == "import_file_unreadable"


def test_a_screenshot_is_one_page_and_a_source_has_none(tmp_path: Path) -> None:
    shot: Path = tmp_path / "shot.png"
    shot.write_bytes(png_bytes())
    source: Path = tmp_path / "exam.tex"
    source.write_bytes("\\section{Aufgabe 1}\r\nÄpfel".encode())
    files = [
        MaterialFile(path=shot, name="shot.png", kind="image"),
        MaterialFile(path=source, name="exam.tex", kind="text"),
    ]
    assert [check_file(file) for file in files] == [1, 0]
    material = read_material(files)
    assert len(material.pages) == 1
    assert material.sources[0].text == "\\section{Aufgabe 1}\nÄpfel"


def test_a_word_file_gives_its_text_tables_and_pictures(tmp_path: Path) -> None:
    body: str = (
        paragraph("Aufgabe 1: Zeichne das ERD.")
        + paragraph("", picture="rId1")
        + "<w:tbl><w:tr><w:tc>"
        + paragraph("Variable")
        + "</w:tc><w:tc>"
        + paragraph("Bedeutung")
        + "</w:tc></w:tr></w:tbl>"
        + paragraph("Windows drawing:", picture="rId2")
    )
    path: Path = docx(
        tmp_path / "exam.docx",
        body,
        media={"image1.png": png_bytes(), "image2.emf": b"not a picture"},
        rels={"rId1": "media/image1.png", "rId2": "media/image2.emf"},
    )
    word = read_docx(MaterialFile(path=path, name="exam.docx", kind="docx"), 4)
    assert word.text == (
        "Aufgabe 1: Zeichne das ERD.\n[picture 4]\n\nVariable | Bedeutung\n\n"
        "Windows drawing:[picture 5: not readable]"
    )
    assert [(p.number, p.media_type) for p in word.pictures] == [(4, "image/png")]
    assert word.next_picture == 6


def test_word_pictures_keep_their_numbers_over_several_files(tmp_path: Path) -> None:
    """An unreadable picture keeps its number, so the next file's pictures don't reuse it and
    each number the AI names is the picture it saw."""
    first: Path = docx(
        tmp_path / "a.docx",
        paragraph("drawing", picture="rId1") + paragraph("chart", picture="rId2"),
        media={"d.emf": b"not a picture", "c.png": png_bytes(colour="red")},
        rels={"rId1": "media/d.emf", "rId2": "media/c.png"},
    )
    second: Path = docx(
        tmp_path / "b.docx",
        paragraph("graph", picture="rId1"),
        media={"g.png": png_bytes(colour="blue")},
        rels={"rId1": "media/g.png"},
    )
    material = read_material(
        [
            MaterialFile(path=first, name="a.docx", kind="docx"),
            MaterialFile(path=second, name="b.docx", kind="docx"),
        ]
    )
    assert [source.text for source in material.sources] == [
        "drawing[picture 1: not readable]\nchart[picture 2]",
        "graph[picture 3]",
    ]
    assert [picture.number for picture in material.pictures] == [2, 3]
    assert material.picture_numbers == {2, 3}


def test_word_pictures_are_capped_over_the_whole_import(tmp_path: Path) -> None:
    body: str = paragraph("a", picture="rId1") + paragraph("b", picture="rId1")
    path: Path = docx(
        tmp_path / "exam.docx", body, media={"i.png": png_bytes()}, rels={"rId1": "media/i.png"}
    )
    word = read_docx(MaterialFile(path=path, name="exam.docx", kind="docx"), 1, room=1)
    assert word.text == "a[picture 1]\nb[picture 2: not included]"
    assert len(word.pictures) == 1


def test_a_word_file_that_unpacks_too_large_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(exam_material, "MAX_UNPACKED_BYTES", 100)
    path: Path = docx(tmp_path / "big.docx", paragraph("x" * 200), media={}, rels={})
    with pytest.raises(MaterialError) as caught:
        check_file(MaterialFile(path=path, name="big.docx", kind="docx"))
    assert caught.value.code == "import_file_too_large"


def test_not_a_word_file(tmp_path: Path) -> None:
    path: Path = tmp_path / "fake.docx"
    path.write_bytes(b"PK no zip")
    with pytest.raises(MaterialError) as caught:
        check_file(MaterialFile(path=path, name="fake.docx", kind="docx"))
    assert caught.value.code == "import_file_unreadable"


def test_a_figure_is_cut_a_little_larger_and_trimmed() -> None:
    page: Image.Image = Image.new(mode="RGB", size=(1000, 1400), color="white")
    ImageDraw.Draw(page).rectangle((300, 400, 599, 699), outline="black", width=3)
    # The AI's area ends at x = 595, inside the drawing; the margin brings its edge back.
    cut: Image.Image = cut_figure(page, Box(left=0.2, top=0.25, right=0.595, bottom=0.55))
    assert cut.size == (300 + 16, 300 + 16)  # the drawing and 8 pixels of white around it


def test_half_a_line_the_edge_cuts_through_is_left_out() -> None:
    page: Image.Image = Image.new(mode="RGB", size=(1000, 1400), color="white")
    draw = ImageDraw.Draw(page)
    draw.rectangle((100, 380, 900, 398), fill="black")  # a line of the task text above
    draw.rectangle((300, 430, 599, 729), outline="black", width=3)
    # The area's top (with the margin, y = 389) cuts through the text line.
    cut: Image.Image = cut_figure(page, Box(left=0.25, top=0.3, right=0.65, bottom=0.53))
    assert cut.size == (300 + 16, 300 + 16)


def test_a_border_below_running_out_at_the_sides_is_left_out() -> None:
    page: Image.Image = Image.new(mode="RGB", size=(1000, 1400), color="white")
    draw = ImageDraw.Draw(page)
    draw.rectangle((300, 400, 599, 699), outline="black", width=3)
    draw.line((0, 760, 999, 760), fill="black", width=2)  # the top of an answer box
    cut: Image.Image = cut_figure(page, Box(left=0.25, top=0.27, right=0.65, bottom=0.53))
    assert cut.size == (300 + 16, 300 + 16)


def test_a_separate_part_of_the_figure_inside_the_area_stays() -> None:
    page: Image.Image = Image.new(mode="RGB", size=(1000, 1400), color="white")
    draw = ImageDraw.Draw(page)
    draw.rectangle((300, 400, 599, 699), outline="black", width=3)
    draw.text((420, 740), "Abb. 1", fill="black")  # a caption below, inside the area
    cut: Image.Image = cut_figure(page, Box(left=0.25, top=0.27, right=0.65, bottom=0.56))
    assert cut.height > 300 + 16


def test_a_blank_area_stays_as_cut() -> None:
    page: Image.Image = Image.new(mode="RGB", size=(1000, 1000), color="white")
    assert cut_figure(page, Box(left=0.1, top=0.1, right=0.2, bottom=0.2)).size == (130, 130)


def test_folders_of_removed_imports_are_deleted(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    for import_id in (1, 2):
        data_dir.import_file(import_id, 1, "pdf").parent.mkdir(parents=True)
        data_dir.import_file(import_id, 1, "pdf").write_bytes(b"x")
    (data_dir.imports / "stray.tmp").write_bytes(b"x")
    assert remove_unused(data_dir, import_ids={2}) == 2
    assert [p.name for p in data_dir.imports.iterdir()] == ["2"]


@pytest.mark.parametrize(
    ("folder", "pages", "pictures"),
    [
        ("1-complete", 7, 0),
        ("2-exam-only", 3, 0),
        ("3-no-points", 3, 0),
        ("4-partial", 3, 0),
        ("5-screenshots", 3, 0),
        ("6-word", 0, 1),
        ("7-markdown", 1, 0),
    ],
)
def test_the_import_test_material_can_be_read(folder: str, pages: int, pictures: int) -> None:
    """The material in tests/fixtures/imports (see its README)."""
    files: list[MaterialFile] = [
        MaterialFile(path=path, name=path.name, kind=file_kind(path.name))
        for path in sorted((Path(__file__).parents[1] / "fixtures" / "imports" / folder).iterdir())
    ]
    assert sum(check_file(file) for file in files) == pages
    material = read_material(files)
    assert len(material.pictures) == pictures
    # The quick page list numbers the pages as the AI got them.
    assert [(p.file, p.index) for p in material_pages(files)] == [
        (p.file, p.index) for p in material.pages
    ]
