"""Серверная статистика HTTP и connection endpoint."""

from __future__ import annotations

from dds_web.observability import RequestLatencyStats
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _Bus:
    def has_subscribers_for_prefix(self, _prefix: str) -> bool:
        return False

    def publish(self, _event) -> None:
        return None


def test_request_latency_stats_percentiles() -> None:
    stats = RequestLatencyStats(maxlen=10)
    for index, duration in enumerate([10, 20, 30, 40, 500]):
        stats.record("GET", "/api/search", 200 if index < 4 else 500, duration)
    snapshot = stats.snapshot()
    assert snapshot["samples"] == 5
    assert snapshot["errors"] == 1
    assert snapshot["p50_ms"] == 30
    assert snapshot["p95_ms"] == 500
    assert snapshot["paths"]["GET /api/search"]["samples"] == 5


def test_request_middleware_records_stats() -> None:
    from dds_web.http_observability import events_middleware

    app = FastAPI()
    app.state.event_bus = _Bus()
    app.state.request_stats = RequestLatencyStats()

    @app.middleware("http")
    async def record(request, call_next):
        return await events_middleware(request, call_next)

    @app.get("/ping")
    async def ping() -> dict[str, str]:
        return {"ok": "1"}

    with TestClient(app) as client:
        assert client.get("/ping").status_code == 200
    snapshot = app.state.request_stats.snapshot()
    assert snapshot["samples"] == 1
    assert snapshot["paths"]["GET /ping"]["samples"] == 1


def test_connection_endpoint_without_stats() -> None:
    from dds_web.routers.system import system_connection

    app = FastAPI()
    app.state.request_stats = None
    app.get("/api/system/connection")(system_connection)
    with TestClient(app) as client:
        response = client.get("/api/system/connection")
    assert response.status_code == 200
    assert response.json()["api"]["samples"] == 0
