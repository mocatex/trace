"""Serves the built Vue app. Only in Docker; in development, Vite serves the frontend."""

from pathlib import Path
from typing import Final

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

KEEP: Final[dict[str, str]] = {"Cache-Control": "public, max-age=31536000, immutable"}
"""For /assets/: Vite puts a hash of the content into each name."""
ASK_AGAIN: Final[dict[str, str]] = {"Cache-Control": "no-cache"}
"""For the rest, above all index.html: after an update it names other assets."""


def serve_frontend(app: FastAPI, directory: Path) -> None:
    """Real files (JS, CSS, icons) are returned as they are. Every other path gets index.html,
    so the Vue router shows the right page, e.g. after reloading /classes/3; except under
    /assets/, where a missing file is an old version's and a page in its place would only confuse
    the browser.

    Register this after all API routers: it answers every path they don't.
    """
    root: Path = directory.resolve()
    index: Path = root / "index.html"

    @app.get(path="/{path:path}", include_in_schema=False)
    def frontend(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/") or "\0" in path:
            raise HTTPException(status_code=404)  # unknown API paths stay JSON errors
        is_asset: bool = path.startswith("assets/")
        file: Path = (root / path).resolve()
        if file.is_file() and file.is_relative_to(other=root):  # never outside the frontend folder
            return FileResponse(path=file, headers=KEEP if is_asset else ASK_AGAIN)
        if is_asset:
            raise HTTPException(status_code=404)
        return FileResponse(path=index, headers=ASK_AGAIN)
