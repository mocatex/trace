"""Builds the made-up exam material for trying the AI import (see README.md in this folder).

Needs pdflatex and pandoc. Run from the backend folder:

    uv run python tests/fixtures/imports/build.py

The results are committed, so nobody else needs LaTeX or pandoc.
"""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pypdfium2 as pdfium

HERE: Path = Path(__file__).parent

VARIANTS: dict[str, dict[str, str]] = {
    # folder: {file name: switches}
    "1-complete": {
        "exam.pdf": r"\pointstrue",
        "solutions.pdf": r"\pointstrue\solutionstrue\rubrictrue",
    },
    "2-exam-only": {"exam.pdf": r"\pointstrue"},
    "3-no-points": {"exam.pdf": ""},
    "4-partial": {"exam.pdf": r"\pointstrue\solutionstrue\rubrictrue\partialtrue"},
}


def main() -> None:
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        for name in ("import-exam.tex", "flowchart.tex"):
            shutil.copy(HERE / name, folder / name)
        for variant, files in VARIANTS.items():
            target: Path = HERE / variant
            target.mkdir(exist_ok=True)
            for file, switches in files.items():
                pdf: Path = latex(folder, r"\def\switches{" + switches + r"}\input{import-exam}")
                shutil.copy(pdf, target / file)
        shutil.copy(HERE / "import-exam.tex", HERE / "1-complete" / "exam.tex")
        screenshots(HERE / "2-exam-only" / "exam.pdf", HERE / "5-screenshots")
        flowchart: Path = folder / "flowchart.png"
        picture(latex(folder, flowchart_document()), flowchart)
        word(flowchart)
        markdown: Path = HERE / "7-markdown"
        markdown.mkdir(exist_ok=True)
        shutil.copy(HERE / "exam.md", markdown / "exam.md")
        shutil.copy(flowchart, markdown / "flowchart.png")


def latex(folder: Path, source: str) -> Path:
    """Builds `source` (one line of TeX) in `folder` and returns the PDF."""
    for _ in range(2):  # the header needs a second run for the page numbers
        subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-jobname=out", source],
            cwd=folder,
            check=True,
            capture_output=True,
        )
    return folder / "out.pdf"


def flowchart_document() -> str:
    return (
        r"\documentclass[border=4mm]{standalone}\usepackage[T1]{fontenc}"
        r"\usepackage[scaled]{helvet}\renewcommand\familydefault{\sfdefault}"
        r"\usepackage{tikz}\usetikzlibrary{shapes.geometric, arrows.meta, positioning}"
        r"\begin{document}\input{flowchart}\end{document}"
    )


def picture(pdf: Path, png: Path, dpi: int = 200) -> None:
    document = pdfium.PdfDocument(pdf)
    try:
        document[0].render(scale=dpi / 72).to_pil().save(png, optimize=True)
    finally:
        document.close()


def screenshots(pdf: Path, folder: Path) -> None:
    """Every page as a PNG at 144 dpi, like a screenshot on a Retina screen."""
    folder.mkdir(exist_ok=True)
    document = pdfium.PdfDocument(pdf)
    try:
        for index in range(len(document)):
            image = document[index].render(scale=144 / 72).to_pil()
            image.save(folder / f"page-{index + 1}.png", dpi=(144, 144), optimize=True)
    finally:
        document.close()


def word(flowchart: Path) -> None:
    """The Markdown version as a Word file, with the flowchart embedded."""
    folder: Path = HERE / "6-word"
    folder.mkdir(exist_ok=True)
    subprocess.run(
        ["pandoc", str(HERE / "exam.md"), "-o", str(folder / "exam.docx")],
        cwd=flowchart.parent,  # where the picture is
        check=True,
    )


if __name__ == "__main__":
    main()
