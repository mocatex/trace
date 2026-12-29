"""Where things live in the data directory. The only module that knows the layout."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class DataDir:
    root: Path

    @property
    def database(self) -> Path:
        return self.root / "db.sqlite"

    def database_backup(self, revision: str) -> Path:
        """Copy of the database before migrating away from `revision`."""
        return self.root / f"db.sqlite.bak-{revision}"

    @property
    def lock_file(self) -> Path:
        return self.root / "trace.lock"

    @property
    def figures(self) -> Path:
        """Figure pictures, named by their content (SHA-256): exercises with the same picture
        share one file, and replacing a figure never changes another exercise."""
        return self.root / "figures"

    def figure_file(self, sha256: str, extension: str) -> Path:
        return self.figures / f"{sha256}.{extension}"

    @property
    def scans(self) -> Path:
        """The uploaded PDFs, as uploaded: one folder per exam."""
        return self.root / "scans"

    def scan_file(self, exam_id: int, upload_id: int) -> Path:
        return self.scans / str(exam_id) / f"{upload_id}.pdf"

    @property
    def pages(self) -> Path:
        """The rendered pages and their thumbnails: one folder per exam."""
        return self.root / "pages"

    def page_image(self, exam_id: int, page_id: int) -> Path:
        return self.pages / str(exam_id) / f"{page_id}.webp"

    def page_thumbnail(self, exam_id: int, page_id: int) -> Path:
        return self.pages / str(exam_id) / f"{page_id}.thumb.webp"

    @property
    def imports(self) -> Path:
        """The files of AI imports (blank exam material), one folder per import, each file
        named by its place in the upload: 1.pdf, 2.tex, …"""
        return self.root / "imports"

    def import_folder(self, import_id: int) -> Path:
        return self.imports / str(import_id)

    def import_file(self, import_id: int, number: int, extension: str) -> Path:
        return self.import_folder(import_id) / f"{number}.{extension}"

    def reports_of(self, exam_code: str) -> Path:
        """All reports of an exam."""
        return self.root / "reports" / exam_code

    def provisional_reports(self, exam_code: str) -> Path:
        """An exam's student reports after the release, one HTML file per student."""
        return self.reports_of(exam_code) / "provisional"

    def final_reports(self, exam_code: str) -> Path:
        """An exam's final reports, once it's finished."""
        return self.reports_of(exam_code) / "final"

    @property
    def trash(self) -> Path:
        """The files of deleted exams and classes: a folder per deletion."""
        return self.root / "trash"

    @property
    def models(self) -> Path:
        """Downloaded models: the name reader's, downloaded on first use."""
        return self.root / "models"

    def name_reader(self, revision: str) -> Path:
        return self.models / "trocr-small-handwritten" / revision[:12]
