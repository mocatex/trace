"""Turns errors into HTTP responses: not found -> 404, conflict -> 409, impossible input -> 422."""

import json
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from trace_app.services.errors import ConflictError, NotFoundError, ServiceError


class ErrorOut(BaseModel):
    detail: str
    """Readable message (English), e.g. for the log."""
    code: str
    """Stable code the UI translates, e.g. "class_name_taken"."""
    ids: list[int] = Field(default_factory=list)
    """The items that caused it, e.g. the students of a batch that can't be removed."""


ERROR_RESPONSES: dict[int | str, dict[str, object]] = {
    404: {"model": ErrorOut},
    409: {"model": ErrorOut},
}
"""Routers pass this as `responses`, so the error shape appears in the API types."""


def register_error_handlers(app: FastAPI) -> None:
    def handle(_request: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, ServiceError)
        status: Literal[404, 409] = 404 if isinstance(error, NotFoundError) else 409
        return JSONResponse(
            status_code=status,
            content=ErrorOut(detail=error.message, code=error.code, ids=error.ids).model_dump(),
        )

    def handle_invalid(_request: Request, error: Exception) -> Response:
        """Like FastAPI's own, which fails if the refused input can't be written as UTF-8."""
        assert isinstance(error, RequestValidationError)
        return Response(
            status_code=422,
            content=json.dumps({"detail": jsonable_encoder(error.errors())}),
            media_type="application/json",
        )

    def handle_too_large(_request: Request, error: Exception) -> JSONResponse:
        """A number SQLite can't store, e.g. as an id in the address."""
        if "SQLite" not in str(error):
            raise error
        return JSONResponse(
            status_code=422,
            content=ErrorOut(detail=str(error), code="number_too_large").model_dump(),
        )

    app.add_exception_handler(
        exc_class_or_status_code=RequestValidationError, handler=handle_invalid
    )
    app.add_exception_handler(exc_class_or_status_code=OverflowError, handler=handle_too_large)
    app.add_exception_handler(exc_class_or_status_code=NotFoundError, handler=handle)
    app.add_exception_handler(exc_class_or_status_code=ConflictError, handler=handle)
