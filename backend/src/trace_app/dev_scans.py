"""Made-up "scanned" exams, for tests and for trying TRACE by hand (development only).

Run it with: uv run python -m trace_app.dev_scans   (in backend/)

Writes sets of scans into backend/tests/fixtures/generated/ (gitignored), the same pixels on
every run. Each set is a folder with its PDFs and a manifest.json that says what is in them:
whose copy is where, which pages are upside down, extra sheets, blank answers. Tests check
TRACE's results against it.

The scans are made from the made-up LaTeX exam in backend/tests/fixtures/exams/: its blank
PDFs are rendered at 150 DPI, the made-up students' answers are "handwritten" in Comic Neue,
and every page gets what a scanner adds (a small shift and tilt, paper tone, noise, JPEG).
`--exams` first rebuilds the blank PDFs and their layouts with LaTeX (needs latexmk); that is
only needed after changing test1.tex.
"""

import argparse
import json
import os
import shutil
import subprocess
import time
import zlib
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from typing import Final

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from trace_app.dev_classes import INF23A, INF23A_LEFT, INF23B
from trace_app.domain.regions import Rect
from trace_app.domain.student_list import parse_student_list

FIXTURES_DIR: Final[Path] = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
EXAMS_DIR: Final[Path] = FIXTURES_DIR / "exams"
FONTS_DIR: Final[Path] = FIXTURES_DIR / "fonts"
GENERATED_DIR: Final[Path] = FIXTURES_DIR / "generated"

DPI: Final = 150
SEED: Final = 2026
MM: Final = DPI / 25.4
"""Pixels per millimetre."""
SCAN_TIME: Final = time.strptime("2026-10-20 14:30", "%Y-%m-%d %H:%M")
"""Date in the PDFs' metadata, fixed so that every run writes the same bytes."""
BUILD_EPOCH: Final = str(int(datetime(2026, 10, 1, tzinfo=UTC).timestamp()))
"""Date LaTeX writes into the blank exams, for the same reason."""


# --- The printed exam ----------------------------------------------------------------------


@dataclass(frozen=True)
class ExamPrint:
    """One printed form of the test exam: its blank PDF in EXAMS_DIR and what LaTeX prints."""

    name: str
    """File name without .pdf (and of its .layout)."""
    code: str
    title: str
    date: str
    variant: str | None
    age: int
    """The number in exercise 1."""


CLASS_EXAM: Final = ExamPrint(
    name="test1", code="M319-INF23A-01", title="Test 1: Grundlagen", date="20.10.2026",
    variant=None, age=17,
)  # fmt: skip
VARIANT_A: Final = ExamPrint(
    name="test1-A", code="M319-INF23B-01-A", title="Test 1", date="22.10.2026",
    variant="A", age=17,
)  # fmt: skip
VARIANT_B: Final = replace(VARIANT_A, name="test1-B", code="M319-INF23B-01-B", variant="B", age=16)
PRINTS: Final = (CLASS_EXAM, VARIANT_A, VARIANT_B)
PAGES_PER_COPY: Final = 3


@dataclass(frozen=True)
class Field:
    """A box printed on the exam, in mm from the top left corner of its page."""

    kind: str
    """"name", "class" or "answer"."""
    page: int
    label: str
    """The exercise's label for an answer box."""
    x: float
    y: float
    w: float
    h: float

    def rect(self, around: float = 0.0) -> Rect:
        """The box as fractions of its A4 page (210 x 297 mm), `around` mm larger on every
        side: a region as a teacher draws it."""
        return Rect(
            x=(self.x - around) / 210,
            y=(self.y - around) / 297,
            width=(self.w + 2 * around) / 210,
            height=(self.h + 2 * around) / 297,
        )

    def pixels(self) -> tuple[int, int, int, int]:
        """Left, top, right and bottom in pixels."""
        return (
            round(self.x * MM),
            round(self.y * MM),
            round((self.x + self.w) * MM),
            round((self.y + self.h) * MM),
        )


@cache
def layout(exam: ExamPrint) -> tuple[Field, ...]:
    """The boxes of a printed form, as LaTeX wrote them while building its PDF."""
    lines: list[str] = (EXAMS_DIR / f"{exam.name}.layout").read_text().splitlines()
    fields: list[Field] = []
    for line in lines:
        kind, page, label, x, y, w, h = line.split(";")
        fields.append(Field(kind, int(page), label, float(x), float(y), float(w), float(h)))
    return tuple(fields)


@cache
def blank_pages(exam: ExamPrint) -> tuple[Image.Image, ...]:
    """The form's pages rendered in grey, as if printed on white paper."""
    pdf = pdfium.PdfDocument(EXAMS_DIR / f"{exam.name}.pdf")
    pages: list[Image.Image] = []
    try:
        for index in range(len(pdf)):
            rendered = pdf[index].render(scale=DPI / 72, grayscale=True).to_pil()
            assert isinstance(rendered, Image.Image)  # pypdfium2 has no types for to_pil()
            pages.append(rendered.convert("L"))  # a copy, detached from PDFium's memory
    finally:
        pdf.close()
    return tuple(pages)


def build_exams() -> None:
    """Compile test1.tex into each form's blank PDF and layout in EXAMS_DIR (needs latexmk)."""
    with TemporaryDirectory() as tmp:
        for exam in PRINTS:
            macros: dict[str, str] = {
                "examtitle": exam.title,
                "examdate": exam.date,
                "examcode": exam.code,
                "examvariant": exam.variant or "",
                "examage": str(exam.age),
            }
            pretex: str = "".join(f"\\def\\{name}{{{value}}}" for name, value in macros.items())
            subprocess.run(
                [  # latexmk from TeX Live, found on the PATH
                    "latexmk",
                    "-pdf",
                    "-interaction=nonstopmode",
                    "-halt-on-error",
                    f"-jobname={exam.name}",
                    f"-usepretex={pretex}",
                    f"-outdir={tmp}",
                    str(EXAMS_DIR / "test1.tex"),
                ],
                check=True,
                cwd=tmp,
                capture_output=True,
                # The same PDF bytes on every build: dates from the exam, not the clock.
                env={**os.environ, "SOURCE_DATE_EPOCH": BUILD_EPOCH, "FORCE_SOURCE_DATE": "1"},
            )
            for suffix in (".pdf", ".layout"):
                shutil.copyfile(
                    Path(tmp) / f"{exam.name}{suffix}", EXAMS_DIR / f"{exam.name}{suffix}"
                )
    layout.cache_clear()
    blank_pages.cache_clear()


# --- Made-up students and their answers ----------------------------------------------------


@dataclass(frozen=True, order=True)
class Student:
    last_name: str
    first_name: str


def class_list(text: str, left: str | None = None) -> list[Student]:
    """The active students of a test-data class (`left`: last name of the one who left)."""
    return [
        Student(listed.last_name, listed.first_name)
        for listed in parse_student_list(text).students
        if listed.last_name != left
    ]


ANSWERS: Final[dict[str, dict[str, tuple[str, ...]]]] = {
    "1": {
        "correct": (
            "int alter = {age};",
            'System.out.println("Ich bin " + alter + " Jahre alt.");',
        ),
        "number_in_text": ("int alter = {age};", 'System.out.println("Ich bin {age} Jahre alt.");'),
        "double": (
            "double alter = {age};",
            'System.out.println("Ich bin " + alter + " Jahre alt.");',
        ),
        "no_spaces": (
            "int alter = {age};",
            'System.out.println("Ich bin" + alter + "Jahre alt.");',
        ),
        "printf": ("int alter = {age};", 'System.out.printf("Ich bin %d Jahre alt.%n", alter);'),
    },
    "2": {
        "correct": (
            "public static boolean istVolljaehrig(int alter) {",
            "    return alter >= 18;",
            "}",
        ),
        "if_else": (
            "public static boolean istVolljaehrig(int alter) {",
            "    if (alter >= 18) {",
            "        return true;",
            "    } else {",
            "        return false;",
            "    }",
            "}",
        ),
        "wrong_boundary": (
            "public static boolean istVolljaehrig(int alter) {",
            "    return alter > 18;",
            "}",
        ),
        "no_return_type": (
            "public static istVolljaehrig(int alter) {",
            "    return alter >= 18;",
            "}",
        ),
    },
    "3": {
        "correct": (
            "int summe = 0;",
            "for (int i = 1; i <= 100; i++) {",
            "    summe += i;",
            "}",
            "System.out.println(summe);",
        ),
        "while": (
            "int summe = 0;",
            "int i = 1;",
            "while (i <= 100) {",
            "    summe = summe + i;",
            "    i++;",
            "}",
            "System.out.println(summe);",
        ),
        "off_by_one": (
            "int summe = 0;",
            "for (int i = 1; i < 100; i++) {",
            "    summe += i;",
            "}",
            "System.out.println(summe);",
        ),
        "formula_only": ("int summe = 100 * 101 / 2;", "System.out.println(summe); // 5050"),
        "no_output": ("int summe = 0;", "for (int i = 1; i <= 100; i++) {", "    summe += i;", "}"),
    },
}
"""Answers per exercise, by kind; the first kind is the correct one. {age}: the form's number."""
BLANK: Final = "blank"
"""Answer kind of an exercise the student left empty."""

FIRST_TRIES: Final[dict[str, str]] = {
    "1": 'int alter = "{age}";',
    "2": "if alter >= 18 then true",
    "3": "for (i = 0; i < 100)",
}
"""What a student wrote first and crossed out, per exercise."""

NAMES_AS_WRITTEN: Final[dict[Student, str]] = {
    Student("Ärni", "Zoë"): "Zoe Aerni",
    Student("Schneider", "Lea"): "Lea Schnieder",
    Student("Huber", "Noah"): "noah huber",
    Student("Meier", "Mia"): "Meier Mia",
    Student("Weber", "Luca"): "L. Weber",
    Student("Zürcher", "Jan"): "Jan Zuercher",
    Student("Bühler", "Emma"): "Bühler, Emma",
}
"""Names not written as "first last": umlauts spelled out, a typo, last name first, initials."""

FONTS: Final = (
    "ComicNeue-Regular.otf",
    "ComicNeue-Light.otf",
    "ComicNeue-RegularItalic.otf",
    "ComicNeue-LightItalic.otf",
    "ComicNeueAngular-Regular.otf",
)


@dataclass(frozen=True)
class Hand:
    """How one student writes."""

    font: str
    size: int
    """Font size in pixels."""
    ink: int
    """Grey level of the pen: dark for black, lighter for blue."""
    line_height: float
    tilt: float
    """Largest tilt of a line, in degrees."""


@dataclass
class Copy:
    """One student's filled-in exam."""

    student: Student
    exam: ExamPrint
    hand: Hand
    name_written: str
    class_written: str
    answers: dict[str, str]
    """Exercise label → answer kind (a key of ANSWERS, or BLANK)."""
    crossed_out: set[str] = field(default_factory=set)
    """Exercises that start with a crossed-out first try."""
    upside_down: set[int] = field(default_factory=set)
    """Pages of the copy (1-based, the extra sheet included) fed upside down."""
    extra_sheet: bool = False
    """Exercise 3 continues on an extra sheet, the copy's last page."""


def make_copy(student: Student, exam: ExamPrint, class_name: str) -> Copy:
    """A student's copy: answers, name and handwriting are the same in every set."""
    rng = Random(f"{SEED}:{student.last_name}:{student.first_name}")
    hand = Hand(
        font=rng.choice(FONTS),
        size=rng.randint(28, 34),
        ink=rng.choice((20, 35, 50, 70)),
        line_height=rng.uniform(1.35, 1.7),
        tilt=rng.uniform(0.2, 0.9),
    )
    answers: dict[str, str] = {
        label: rng.choices(list(kinds), weights=[3] + [1] * (len(kinds) - 1))[0]
        for label, kinds in ANSWERS.items()
    }
    class_written: str = rng.choice(
        (class_name, class_name, class_name.capitalize(), class_name.replace("INF", "INF "))
    )
    name: str = NAMES_AS_WRITTEN.get(student, f"{student.first_name} {student.last_name}")
    return Copy(student, exam, hand, name, class_written, answers)


# --- Writing and scanning ------------------------------------------------------------------


@cache
def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONTS_DIR / name, size)


def _write_line(
    page: Image.Image, text: str, at: tuple[int, int], hand: Hand, rng: Random
) -> tuple[int, int]:
    """Write one line, slightly tilted; returns its width and height on the page."""
    font: ImageFont.FreeTypeFont = _font(hand.font, hand.size)
    _, _, right, bottom = font.getbbox(text)
    mask: Image.Image = Image.new("L", (int(right) + 6, int(bottom) + 6), 0)
    ImageDraw.Draw(mask).text((3, 3), text, fill=255, font=font)
    mask = mask.rotate(
        rng.uniform(-hand.tilt, hand.tilt), resample=Image.Resampling.BICUBIC, expand=True
    )
    x, y = at
    page.paste(hand.ink, (x, y, x + mask.width, y + mask.height), mask)
    return mask.width, mask.height


def _strike(
    page: Image.Image, at: tuple[int, int], size: tuple[int, int], hand: Hand, rng: Random
) -> None:
    """Cross out what was written at `at`: two strokes through its middle."""
    (x, y), (width, height) = at, size
    middle: int = y + height // 2
    draw = ImageDraw.Draw(page)
    for _ in range(2):
        draw.line(
            [(x - 4, middle + rng.randint(-6, 6)), (x + width + 4, middle + rng.randint(-6, 6))],
            fill=hand.ink,
            width=3,
        )


def _write_lines(
    page: Image.Image,
    box: Field,
    lines: Sequence[str],
    hand: Hand,
    rng: Random,
    *,
    crossed: int = 0,
) -> None:
    """Write `lines` into `box` from the top; the first `crossed` lines are struck through."""
    left, top, _, _ = box.pixels()
    y: int = top + rng.randint(14, 30)
    for number, line in enumerate(lines):
        at: tuple[int, int] = (left + rng.randint(16, 40), y)
        size: tuple[int, int] = _write_line(page, line, at, hand, rng)
        if number < crossed:
            _strike(page, at, size, hand, rng)
        y += round(hand.size * hand.line_height) + rng.randint(-3, 3)


def _write_field(page: Image.Image, box: Field, text: str, hand: Hand, rng: Random) -> None:
    """Write a short text into a one-line field (name, class), roughly centred in height."""
    left, top, _, bottom = box.pixels()
    y: int = top + (bottom - top - hand.size) // 2 - 4 + rng.randint(-3, 3)
    _write_line(page, text, (left + rng.randint(10, 30), y), hand, rng)


def _answer_lines(copy: Copy, label: str) -> list[str]:
    kind: str = copy.answers[label]
    if kind == BLANK:
        return []
    lines: list[str] = [line.replace("{age}", str(copy.exam.age)) for line in ANSWERS[label][kind]]
    if label in copy.crossed_out:
        lines.insert(0, FIRST_TRIES[label].replace("{age}", str(copy.exam.age)))
    return lines


EXTRA_SHEET_AFTER: Final = 3
"""With an extra sheet, exercise 3's box holds this many lines; the rest go on the sheet."""


def write_copy(copy: Copy) -> list[Image.Image]:
    """The copy's pages with everything the student wrote, before scanning."""
    rng = Random(f"{SEED}:write:{copy.student.last_name}:{copy.student.first_name}")
    pages: list[Image.Image] = [page.copy() for page in blank_pages(copy.exam)]
    rest: list[str] = []
    for box in layout(copy.exam):
        page: Image.Image = pages[box.page - 1]
        if box.kind == "name":
            _write_field(page, box, copy.name_written, copy.hand, rng)
        elif box.kind == "class":
            _write_field(page, box, copy.class_written, copy.hand, rng)
        else:
            lines: list[str] = _answer_lines(copy, box.label)
            if copy.extra_sheet and box.label == "3":
                lines, rest = lines[:EXTRA_SHEET_AFTER], lines[EXTRA_SHEET_AFTER:]
                lines.append("-> weiter auf dem Zusatzblatt")
            crossed: int = 1 if box.label in copy.crossed_out else 0
            _write_lines(page, box, lines, copy.hand, rng, crossed=crossed)
    if copy.extra_sheet:
        sheet: Image.Image = Image.new("L", pages[0].size, 255)
        whole_page = Field("answer", 0, "3", x=15, y=15, w=180, h=260)
        heading: list[str] = [f"Zusatzblatt {copy.name_written}", "Aufgabe 3, Fortsetzung:"]
        _write_lines(sheet, whole_page, [*heading, *rest], copy.hand, rng)
        pages.append(sheet)
    return pages


def scan(page: Image.Image, rng: np.random.Generator, *, upside_down: bool = False) -> Image.Image:
    """What a scanner makes of a page: paper tone, a small shift and tilt, blur and noise."""
    paper = int(rng.integers(238, 251))
    scanned: Image.Image = page.point([value * paper // 255 for value in range(256)])
    if upside_down:
        scanned = scanned.rotate(180)
    scanned = scanned.rotate(
        float(rng.uniform(-0.35, 0.35)),
        resample=Image.Resampling.BICUBIC,
        translate=(int(rng.integers(-15, 16)), int(rng.integers(-15, 16))),
        fillcolor=paper,
    ).filter(ImageFilter.GaussianBlur(radius=0.5))
    noisy = np.asarray(scanned, dtype=np.float32) + rng.normal(0.0, 3.5, (page.height, page.width))
    return Image.fromarray(np.clip(noisy, 0, 255).astype(np.uint8))


def empty_back(front: Image.Image, rng: np.random.Generator) -> Image.Image:
    """The empty back of a page in a duplex scan: a little of the front shows through."""
    show_through: Image.Image = ImageOps.mirror(front).point(
        [255 - (255 - value) * 4 // 100 for value in range(256)]
    )
    return scan(show_through, rng)


# --- Sets ----------------------------------------------------------------------------------


@dataclass
class FilePlan:
    """One PDF of a set: which copies are scanned into it, one after another."""

    file: str
    variant: str | None
    """"A" or "B" for a stack of one variant, "mixed", or None for a class exam."""
    copies: list[Copy]
    duplex: bool = False
    """Scanned on both sides: an empty back after every page."""


@dataclass
class SetPlan:
    name: str
    class_name: str
    description: str
    files: list[FilePlan]
    absent: list[Student]
    """Active students of the class without a copy in this set."""


@dataclass
class PageEntry:
    index: int
    """0-based page of the file."""
    exam_page: int | None
    """Printed page (1-based); None for an extra sheet."""
    upside_down: bool


@dataclass
class CopyEntry:
    student: Student
    name_written: str
    variant: str | None
    pages: list[PageEntry]
    answers: dict[str, str]
    """Exercise label → answer kind: see ANSWERS ("blank": nothing written)."""
    crossed_out: list[str]
    extra_sheet: bool


@dataclass
class Upload:
    file: str
    variant: str | None
    page_count: int
    empty_pages: list[int]
    """0-based pages that are empty backs (duplex scan)."""
    copies: list[CopyEntry]


@dataclass
class Manifest:
    """What a set's files hold: the truth that tests compare TRACE's results with."""

    set: str
    description: str
    class_name: str
    dpi: int
    pages_per_copy: int
    uploads: list[Upload]
    absent: list[Student]


def _shuffled(copies: list[Copy], set_name: str) -> list[Copy]:
    """The copies in the order they came back: not sorted by name."""
    shuffled: list[Copy] = list(copies)
    Random(f"{SEED}:order:{set_name}").shuffle(shuffled)
    return shuffled


def _messy(copies: list[Copy]) -> list[Copy]:
    """Ten copies, most with one thing wrong (the first student is absent)."""
    messy: list[Copy] = [replace(copy) for copy in copies[1:]]
    messy[1].upside_down = {1, 2, 3}  # the whole copy fed upside down
    messy[4].upside_down = {2}  # one page upside down
    messy[6].extra_sheet = True
    messy[6].answers = {**messy[6].answers, "3": "while"}  # long enough to need the sheet
    messy[2].crossed_out = {"1"}
    for number, label in ((0, "3"), (3, "2"), (7, "3")):
        messy[number].answers = {**messy[number].answers, label: BLANK}
    return messy


def plan_sets() -> list[SetPlan]:
    """Every set: which copies go into which file. Quick: nothing is drawn yet."""
    inf23a: list[Copy] = [
        make_copy(s, CLASS_EXAM, "INF23a") for s in class_list(INF23A, INF23A_LEFT)
    ]
    inf23b: list[Copy] = [
        make_copy(student, VARIANT_A if number % 2 == 0 else VARIANT_B, "INF23b")
        for number, student in enumerate(class_list(INF23B))
    ]
    clean: list[Copy] = _shuffled(inf23a, "clean")
    messy: list[Copy] = _messy(_shuffled(inf23a, "messy"))
    variants: list[Copy] = _shuffled(inf23b, "variants")
    singles: list[Copy] = [replace(copy) for copy in inf23a[:3]]
    singles[1].upside_down = {3}
    a, b = "A", "B"
    plans: list[SetPlan] = [
        SetPlan("clean", "INF23a", "One copy per active student, upright, pages in order.",
                [FilePlan("clean.pdf", None, clean)], []),
        SetPlan("messy", "INF23a", "One student absent; a copy upside down, one page upside "
                "down, an extra sheet, blank answers, a crossed-out start.",
                [FilePlan("messy.pdf", None, messy)], []),
        SetPlan("variants", "INF23b", "A stack per variant.",
                [FilePlan("variant-A.pdf", a, [c for c in variants if c.exam.variant == a]),
                 FilePlan("variant-B.pdf", b, [c for c in variants if c.exam.variant == b])], []),
        SetPlan("mixed", "INF23b", "Variants A and B in one stack.",
                [FilePlan("mixed.pdf", "mixed", _shuffled(inf23b, "mixed"))], []),
        SetPlan("duplex", "INF23a", "The clean stack scanned on both sides: an empty back "
                "after every page.", [FilePlan("duplex.pdf", None, clean, duplex=True)], []),
        SetPlan("singles", "INF23a", "One PDF per student (not the whole class); one page "
                "upside down.", [FilePlan(_single_name(c), None, [c]) for c in singles], []),
    ]  # fmt: skip
    for plan in plans:
        if plan.name != "singles":
            everyone: list[Copy] = inf23a if plan.class_name == "INF23a" else inf23b
            present: set[Student] = {c.student for f in plan.files for c in f.copies}
            plan.absent = sorted(c.student for c in everyone if c.student not in present)
    return plans


def _single_name(copy: Copy) -> str:
    """A file name like one a teacher might get: Mueller_Anna.pdf."""
    name: str = f"{copy.student.last_name}_{copy.student.first_name}"
    for letter, spelled in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("Ä", "Ae"), ("ë", "e")):
        name = name.replace(letter, spelled)
    return f"{name}.pdf"


def _pages_of(copy: Copy) -> int:
    return PAGES_PER_COPY + (1 if copy.extra_sheet else 0)


def manifest(plan: SetPlan) -> Manifest:
    """What the set's files will hold, page by page."""
    uploads: list[Upload] = []
    for file in plan.files:
        upload = Upload(file.file, file.variant, page_count=0, empty_pages=[], copies=[])
        for copy in file.copies:
            pages: list[PageEntry] = []
            for position in range(1, _pages_of(copy) + 1):
                exam_page: int | None = position if position <= PAGES_PER_COPY else None
                pages.append(PageEntry(upload.page_count, exam_page, position in copy.upside_down))
                upload.page_count += 1
                if file.duplex:
                    upload.empty_pages.append(upload.page_count)
                    upload.page_count += 1
            upload.copies.append(
                CopyEntry(copy.student, copy.name_written, copy.exam.variant, pages,
                          copy.answers, sorted(copy.crossed_out), copy.extra_sheet)
            )  # fmt: skip
        uploads.append(upload)
    return Manifest(
        plan.name, plan.description, plan.class_name, DPI, PAGES_PER_COPY, uploads, plan.absent
    )


def scan_file(file: FilePlan) -> list[Image.Image]:
    """The scanned pages of one file, in the order `manifest` lists them."""
    pages: list[Image.Image] = []
    for copy in file.copies:
        for position, written in enumerate(write_copy(copy), start=1):
            rng: np.random.Generator = np.random.default_rng(
                [SEED, zlib.crc32(file.file.encode()), len(pages)]
            )
            pages.append(scan(written, rng, upside_down=position in copy.upside_down))
            if file.duplex:
                pages.append(empty_back(written, rng))
    return pages


def write_pdf(path: Path, pages: Sequence[Image.Image]) -> None:
    """An image-only PDF like a scanner's: JPEG pages at DPI, fixed dates."""
    first, *rest = pages
    first.save(
        path,
        format="PDF",
        save_all=True,
        append_images=rest,
        resolution=DPI,
        quality=70,
        title="",
        creationDate=SCAN_TIME,
        modDate=SCAN_TIME,
    )


def make_sets(out_dir: Path, only: Collection[str] | None = None) -> dict[str, Manifest]:
    """Write every set (or those named in `only`) into `out_dir`/<set>/: PDFs and manifest.json."""
    manifests: dict[str, Manifest] = {}
    for plan in plan_sets():
        if only is not None and plan.name not in only:
            continue
        folder: Path = out_dir / plan.name
        folder.mkdir(parents=True, exist_ok=True)
        for file in plan.files:
            write_pdf(folder / file.file, scan_file(file))
        manifests[plan.name] = manifest(plan)
        text: str = json.dumps(asdict(manifests[plan.name]), ensure_ascii=False, indent=2)
        (folder / "manifest.json").write_text(text + "\n", encoding="utf-8")
    return manifests


def main() -> None:
    parser = argparse.ArgumentParser(description="Writes made-up scanned exams for testing.")
    parser.add_argument(
        "--exams", action="store_true", help="rebuild the blank exams with LaTeX first"
    )
    if parser.parse_args().exams:
        build_exams()
        print(f"Rebuilt the blank exams in {EXAMS_DIR}.")
    if GENERATED_DIR.exists():
        shutil.rmtree(GENERATED_DIR)  # only ever generated files
    started: float = time.monotonic()
    manifests: dict[str, Manifest] = make_sets(GENERATED_DIR)
    seconds: float = time.monotonic() - started
    pages: int = sum(upload.page_count for m in manifests.values() for upload in m.uploads)
    print(f"Wrote {len(manifests)} sets ({pages} pages) to {GENERATED_DIR} in {seconds:.1f} s.")


if __name__ == "__main__":
    main()
