"""HTTP middleware и обработчики исключений."""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any
from urllib.parse import quote

from dds_core.domain.database import DatabasePoolTimeoutError
from dds_core.domain.events import RequestCompleted, RequestStarted
from dds_web.api_errors import ApiError
from dds_web.auth import LoginRequiredException
from dds_web.origin_guard import OriginGuardMiddleware
from dds_web.security import SecurityHeadersMiddleware, is_safe_redirect_path
from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send


async def events_middleware(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Публикует RequestStarted/RequestCompleted при наличии подписчиков."""
    event_bus = request.app.state.event_bus
    publish_http = event_bus.has_subscribers_for_prefix("http.")
    stats = getattr(request.app.state, "request_stats", None)
    start_time = time.monotonic()
    status_code = 500
    error_code = ""
    headers = getattr(request, "headers", {})
    supplied = headers.get("X-Correlation-ID", "") if hasattr(headers, "get") else ""
    correlation_id = (
        supplied if re.fullmatch(r"[A-Za-z0-9._-]{8,128}", supplied) else uuid.uuid4().hex
    )
    if getattr(request, "state", None) is not None:
        request.state.correlation_id = correlation_id
    if publish_http:
        event_bus.publish(RequestStarted(method=request.method, path=request.url.path))
    try:
        response = await call_next(request)
        if hasattr(response, "headers"):
            response.headers["X-Correlation-ID"] = correlation_id
        status_code = response.status_code
        if hasattr(response, "headers"):
            error_code = str(response.headers.get("X-DDS-Error-Code", "") or "")
        return response
    finally:
        duration_ms = (time.monotonic() - start_time) * 1000
        if stats is not None:
            stats.record(request.method, request.url.path, status_code, duration_ms)
        if publish_http:
            event_bus.publish(
                RequestCompleted(
                    method=request.method,
                    path=request.url.path,
                    status_code=status_code,
                    duration_ms=duration_ms,
                    error_code=error_code,
                )
            )


async def db_pool_timeout_handler(
    request: Request,  # noqa: ARG001 — контракт FastAPI exception_handler
    exc: DatabasePoolTimeoutError,
) -> JSONResponse:
    """Возвращает 503 вместо бесконечного ожидания read-соединения."""
    return JSONResponse(
        status_code=503,
        content={"detail": str(exc)},
        headers={"Retry-After": "1"},
    )


async def api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "code": exc.code},
        headers={
            **(exc.headers or {}),
            "X-Correlation-ID": getattr(request.state, "correlation_id", ""),
            "X-DDS-Error-Code": exc.code,
        },
    )


async def login_required_handler(
    request: Request,  # noqa: ARG001 — контракт FastAPI exception_handler
    exc: LoginRequiredException,
) -> RedirectResponse:
    """Редиректит на безопасный login URL."""
    redirect_path = exc.redirect_path
    if not is_safe_redirect_path(redirect_path):
        redirect_path = "/"
    safe_path = quote(redirect_path, safe="/")
    return RedirectResponse(url=f"/login?next={safe_path}", status_code=303)


class StaticCacheMiddleware:
    """Добавляет Cache-Control для /static без ломки StaticFiles."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or not str(scope.get("path", "")).startswith("/static/"):
            await self.app(scope, receive, send)
            return
        versioned = b"v=" in bytes(scope.get("query_string") or b"")

        async def send_with_cache(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                value = (
                    b"public, max-age=31536000, immutable" if versioned else b"public, max-age=3600"
                )
                headers.append((b"cache-control", value))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_cache)


class SelectiveGZipMiddleware:
    """GZip для обычных ответов, но не для SSE-потоков."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        minimum_size: int = 1024,
        compresslevel: int = 5,
        excluded_paths: tuple[str, ...] = ("/api/scan/progress",),
    ) -> None:
        self.app = app
        self._excluded = tuple(excluded_paths)
        self._gzip: ASGIApp = GZipMiddleware(
            app,
            minimum_size=minimum_size,
            compresslevel=compresslevel,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = str(scope.get("path") or "")
        if any(path == excluded or path.startswith(excluded + "/") for excluded in self._excluded):
            await self.app(scope, receive, send)
            return
        await self._gzip(scope, receive, send)


def configure_http_app(app: Any, api_router: Any, pages_router: Any) -> None:
    """Монтирует static, middleware, routers и exception handler."""
    from pathlib import Path

    from dds_web.auth import LoginRequiredException
    from dds_web.auto_login import auto_login_middleware
    from fastapi.staticfiles import StaticFiles

    static_dir = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
    app.middleware("http")(events_middleware)
    app.middleware("http")(auto_login_middleware)
    app.add_middleware(SelectiveGZipMiddleware)
    app.add_middleware(StaticCacheMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(OriginGuardMiddleware)
    app.add_exception_handler(
        LoginRequiredException,
        login_required_handler,
    )
    app.add_exception_handler(
        DatabasePoolTimeoutError,
        db_pool_timeout_handler,
    )
    app.add_exception_handler(ApiError, api_error_handler)
    app.include_router(api_router)
    app.include_router(pages_router)
