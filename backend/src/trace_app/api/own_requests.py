"""TRACE has no login: it runs on the teacher's computer and can only be reached from there. But
any website open in the same browser can send requests to it too. This lets only TRACE's own
pages in."""

import logging
from collections.abc import Collection
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger: logging.Logger = logging.getLogger(name=__name__)

LOCAL_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
READING: frozenset[str] = frozenset({"GET", "HEAD", "OPTIONS"})


class OwnRequestsOnly:
    """Middleware. 403 in two cases:

    - `foreign_host`: TRACE was asked for under a name that isn't this computer's own. A website can
      point its name at 127.0.0.1 ("DNS rebinding"): the browser then takes TRACE for a part of that
      website and lets it read everything.
    - `foreign_origin`: another website's page sent a change, e.g. an upload. Browsers don't let it
      read the answer, but the change would be made. They name the page's address in `Origin`;
      programs such as curl send none.
    """

    def __init__(self, app: ASGIApp, hosts: Collection[str] = ()) -> None:
        """`hosts`: further names that are fine (the setting `extra_hosts`)."""
        self._app: ASGIApp = app
        self._hosts: frozenset[str] = LOCAL_HOSTS | {host.lower() for host in hosts}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (code := self._problem(scope)) is not None:
            logger.warning("Refused %s %r: %s", scope["method"], scope["path"], code)
            refused = JSONResponse(
                status_code=403,
                content={"detail": "Open TRACE at http://localhost", "code": code, "ids": []},
            )
            await refused(scope, receive, send)
            return
        await self._app(scope, receive, send)

    def _problem(self, scope: Scope) -> str | None:
        headers = Headers(scope=scope)
        host: str = headers.get("host", "")
        if _name(f"//{host}") not in self._hosts:
            return "foreign_host"
        origin: str | None = headers.get("origin")
        if scope["method"] in READING or origin is None or _place(origin) == host.lower():
            return None
        return "foreign_origin"


def _name(address: str) -> str | None:
    """ "localhost" of "//localhost:8723"; None if it makes no sense."""
    try:
        return urlsplit(address).hostname
    except ValueError:
        return None


def _place(origin: str) -> str | None:
    """ "localhost:8723" of "http://localhost:8723"; None for "null", e.g. a file's page."""
    try:
        return urlsplit(origin).netloc.lower() or None
    except ValueError:
        return None
