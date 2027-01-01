"""Known reasons why TRACE can't start. The log then shows one line instead of a traceback, and the
start scripts (launcher/start.sh, start.ps1) find the reason by its code."""

from typing import ClassVar

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class StartError(RuntimeError):
    """TRACE can't start, and the message says what to do about it."""

    code: ClassVar[str]
    """Known to launcher/start.sh and start.ps1."""

    @property
    def log_line(self) -> str:
        return f"TRACE can't start ({self.code}): {' '.join(str(self).split())}"


class ShortStartErrors:
    """Middleware: Starlette reports every error at startup with its traceback (hundreds of lines);
    for a `StartError`, only its line is passed on to the server's log."""

    def __init__(self, app: ASGIApp) -> None:
        self._app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "lifespan":
            await self._app(scope, receive, send)
            return
        failed: Message | None = None

        async def hold_back(message: Message) -> None:
            nonlocal failed
            if message["type"] == "lifespan.startup.failed":
                failed = message  # the error itself comes right after it
            else:
                await send(message)

        try:
            await self._app(scope, receive, hold_back)
        except BaseException as error:
            if failed is not None:
                short: bool = isinstance(error, StartError)
                await send({**failed, "message": error.log_line} if short else failed)
            raise
