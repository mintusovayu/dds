"""Stable API error codes."""

from __future__ import annotations

from dds_web.api_errors import ApiError, ErrorCode
from dds_web.http_observability import configure_http_app
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient


def test_api_error_returns_code_and_correlation() -> None:
    app = FastAPI()
    app.state.event_bus = type(
        "Bus", (), {"has_subscribers_for_prefix": lambda _self, _p: False}
    )()
    app.state.request_stats = None

    @app.get("/bad")
    def bad() -> None:
        raise ApiError(403, ErrorCode.PATH_FORBIDDEN, "denied")

    configure_http_app(app, APIRouter(), APIRouter())
    with TestClient(app) as client:
        response = client.get("/bad", headers={"X-Correlation-ID": "corr-12345"})
    assert response.status_code == 403
    assert response.json() == {"detail": "denied", "code": "path_forbidden"}
