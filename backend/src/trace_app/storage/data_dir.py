"""Where things live in the data directory. The only module that knows the layout.

Outside `internal/` are the things the teacher may look for in Finder: scans/<exam code>/ with
the PDFs under their own names, reports/<exam code>/, backups/ and trash/. What only TRACE needs
is in `internal/`, named by ids.
"""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class DataDir:
    root: Path

    @property
    def database(self) -> Path:
        return self.root / "db.sqlite"

    def new_database_backup(self, revision: str) -> Path:
        """Copy of the database before migrating away from `revision`, until that worked."""
        return self.backups / f"db.sqlite.bak-{revision}-new"

    def database_backup(self, revision: str, made_at: datetime) -> Path:
        """The same copy afterwards, kept for good: every migration has its own."""
        return self.backups / f"db.sqlite.bak-{revision}-{made_at:%Y-%m-%d-%H%M%S}"

    @property
    def backups(self) -> Path:
        return self.root / "backups"

    @property
    def internal(self) -> Path:
        return self.root / "internal"

    @property
    def lock_file(self) -> Path:
        return self.root / "trace.lock"

    @property
    def launcher(self) -> Path:
        """Written by launcher/setup-link: where this folder is on the teacher's computer."""
        return self.root / "launcher.json"

    @property
    def wanted_version(self) -> Path:
        """The version "Update now" asks launcher/update for; there only until it's done."""
        return self.internal / "wanted-version"

    @property
    def figures(self) -> Path:
        """Figure pictures, named by their content (SHA-256): exercises with the same picture
        share one file, and replacing a figure never changes another exercise."""
        return self.internal / "figures"

    def figure_file(self, sha256: str, extension: str) -> Path:
        return self.figures / f"{sha256}.{extension}"

    @property
    def scans(self) -> Path:
        """The uploaded PDFs, as uploaded: one folder per exam."""
        return self.root / "scans"

    def scans_of(self, exam_code: str) -> Path:
        return self.scans / exam_code

    def scan_file(self, exam_code: str, file_name: str) -> Path:
        """`file_name`: made by storage/scan_files.py, never the name from the browser."""
        return self.scans_of(exam_code) / file_name

    @property
    def pages(self) -> Path:
        """The rendered pages and their thumbnails: one folder per exam."""
        return self.internal / "pages"

    def page_image(self, exam_id: int, page_id: int) -> Path:
        return self.pages / str(exam_id) / f"{page_id}.webp"

    def page_thumbnail(self, exam_id: int, page_id: int) -> Path:
        return self.pages / str(exam_id) / f"{page_id}.thumb.webp"

    @property
    def imports(self) -> Path:
        """The files of AI imports (blank exam material), one folder per import, each file
        named by its place in the upload: 1.pdf, 2.tex, …"""
        return self.internal / "imports"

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
        return self.internal / "models"

    def name_reader(self, revision: str) -> Path:
        return self.models / "trocr-small-handwritten" / revision[:12]
