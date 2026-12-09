"""HTTP correlation id propagation."""

from __future__ import annotations

from types import SimpleNamespace

from dds_web.http_observability import events_middleware
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _client() -> TestClient:
    app = FastAPI()
    app.state.event_bus = SimpleNamespace(has_subscribers_for_prefix=lambda _prefix: False)
    app.state.request_stats = None
    app.middleware("http")(events_middleware)

    @app.get("/ping")
    def ping() -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app)


def test_correlation_id_is_generated_and_echoed() -> None:
    client = _client()
    response = client.get("/ping")
    assert response.headers["X-Correlation-ID"]
    supplied = "client-request-123"
    response = client.get("/ping", headers={"X-Correlation-ID": supplied})
    assert response.headers["X-Correlation-ID"] == supplied
    bad = client.get("/ping", headers={"X-Correlation-ID": "bad value"})
    assert bad.headers["X-Correlation-ID"] != "bad value"
