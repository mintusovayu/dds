"""GZip для API, но не для SSE."""

from __future__ import annotations

from dds_web.http_observability import SelectiveGZipMiddleware
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse, StreamingResponse
from fastapi.testclient import TestClient


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(SelectiveGZipMiddleware, minimum_size=100)

    @app.get("/api/big")
    def big():
        return {"data": "x" * 5000}

    @app.get("/api/scan/progress")
    def sse():
        return StreamingResponse(
            iter(["data: {}\n\n"]),
            media_type="text/event-stream",
        )

    @app.get("/text")
    def text():
        return PlainTextResponse("x" * 5000)

    return app


def test_json_and_text_are_gzipped() -> None:
    with TestClient(_app()) as client:
        for path in ("/api/big", "/text"):
            response = client.get(path, headers={"Accept-Encoding": "gzip"})
            assert response.status_code == 200
            assert response.headers.get("content-encoding") == "gzip"


def test_sse_is_not_gzipped() -> None:
    with TestClient(_app()) as client:
        response = client.get(
            "/api/scan/progress",
            headers={"Accept-Encoding": "gzip"},
        )
        assert response.headers.get("content-encoding") != "gzip"
        assert "data:" in response.text


def test_static_cache_headers(tmp_path) -> None:
    from dds_web.http_observability import StaticCacheMiddleware
    from fastapi.staticfiles import StaticFiles

    (tmp_path / "a.js").write_text("console.log('x')", encoding="utf-8")
    (tmp_path / "a.css").write_text("body{}", encoding="utf-8")
    app = FastAPI()
    app.add_middleware(StaticCacheMiddleware)
    app.mount("/static", StaticFiles(directory=str(tmp_path)), name="static")
    with TestClient(app) as client:
        versioned = client.get("/static/a.js?v=build123")
        plain = client.get("/static/a.css")
    assert "immutable" in versioned.headers["cache-control"]
    assert "max-age=3600" in plain.headers["cache-control"]
