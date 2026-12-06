"""Cross-site origin guard for unsafe browser requests."""

from __future__ import annotations

from typing import Any, ClassVar
from urllib.parse import urlsplit


class OriginGuardMiddleware:
    """Reject cross-site unsafe requests when the browser supplies Origin."""

    _UNSAFE: ClassVar[set[str]] = {"POST", "PUT", "PATCH", "DELETE"}

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or scope.get("method", "GET") not in self._UNSAFE:
            await self.app(scope, receive, send)
            return
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        raw = headers.get("origin") or headers.get("referer")
        if raw:
            source = urlsplit(raw)
            expected = headers.get("host", "")
            if source.scheme not in {"http", "https"} or source.netloc != expected:
                body = b'{"detail":"Cross-site request rejected."}'
                await send({
                    "type": "http.response.start",
                    "status": 403,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode()),
                    ],
                })
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)
