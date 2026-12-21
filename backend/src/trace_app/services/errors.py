"""Errors that services raise; the API turns them into HTTP responses (api/errors.py)."""


class ServiceError(Exception):
    """`code` is stable, so the UI can show a translated message for it."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code: str = code
        self.message: str = message


class NotFoundError(ServiceError):
    def __init__(self, what: str, id: int) -> None:
        super().__init__(
            code=f"{what}_not_found", message=f"{what.replace('_', ' ')} {id} not found"
        )


class ConflictError(ServiceError):
    """The change contradicts existing data, e.g. a class name that is already taken."""
