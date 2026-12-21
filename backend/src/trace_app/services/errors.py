"""Errors that services raise; the API turns them into HTTP responses (api/errors.py)."""

from collections.abc import Sequence


class ServiceError(Exception):
    """`code` is stable, so the UI can show a translated message for it. `ids`: the items that
    caused the error, e.g. the students in a batch that can't be removed."""

    def __init__(self, code: str, message: str, ids: Sequence[int] = ()) -> None:
        super().__init__(message)
        self.code: str = code
        self.message: str = message
        self.ids: list[int] = list(ids)


class NotFoundError(ServiceError):
    def __init__(self, what: str, id: int) -> None:
        super().__init__(
            code=f"{what}_not_found",
            message=f"{what.replace('_', ' ')} {id} not found",
            ids=[id],
        )


class ConflictError(ServiceError):
    """The change contradicts existing data, e.g. a class name that is already taken."""
