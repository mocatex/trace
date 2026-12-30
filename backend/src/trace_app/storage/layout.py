"""Brings a data directory from before M15 into today's layout (storage/data_dir.py): what only
TRACE needs moves into `internal/`, the database's backups into `backups/`. The scans get their
names in services/scans.py, as that needs the database."""

from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import move_folder


def tidy(data_dir: DataDir) -> None:
    """At every start, before the database is opened; usually there is nothing to do."""
    for folder in (data_dir.pages, data_dir.figures, data_dir.imports, data_dir.models):
        move_folder(data_dir.root / folder.name, folder)
    for backup in list(data_dir.root.glob("db.sqlite.bak-*")):
        data_dir.backups.mkdir(exist_ok=True)
        backup.rename(data_dir.backups / backup.name)
