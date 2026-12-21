"""Serves the built Vue app. Only in Docker; in development, Vite serves the frontend."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse


def serve_frontend(app: FastAPI, directory: Path) -> None:
    """Real files (JS, CSS, icons) are returned as they are. Every other path gets index.html,
    so the Vue router shows the right page, e.g. after reloading /classes/3.

    Register this after all API routers: it answers every path they don't.
    """
    root: Path = directory.resolve()
    index: Path = root / "index.html"

    @app.get(path="/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)  # unknown API paths stay JSON errors
        file: Path = (root / path).resolve()
        if file.is_file() and file.is_relative_to(other=root):  # never outside the frontend folder
            return FileResponse(path=file)
        return FileResponse(path=index)
