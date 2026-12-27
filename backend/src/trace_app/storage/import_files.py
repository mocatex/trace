"""The files of AI imports. Found only by the ids of their database rows, never by a path from
the browser."""

from collections.abc import Collection

from trace_app.storage.data_dir import DataDir
from trace_app.storage.files import remove_folder


def remove_import(data_dir: DataDir, import_id: int) -> None:
    """Delete an import's folder with its files (nothing happens if it isn't there)."""
    remove_folder(data_dir.import_folder(import_id))


def remove_unused(data_dir: DataDir, import_ids: Collection[int]) -> int:
    """Delete the folders of imports that no longer exist (e.g. their exam was deleted, or
    TRACE stopped between removing an import and its files). Returns how many folders were
    deleted. Only at startup, while no job writes."""
    if not data_dir.imports.is_dir():
        return 0
    removed: int = 0
    for folder in list(data_dir.imports.iterdir()):
        if not folder.name.isdigit() or int(folder.name) not in import_ids:
            if folder.is_dir():
                remove_folder(folder)
            else:
                folder.unlink()
            removed += 1
    return removed
