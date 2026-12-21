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
