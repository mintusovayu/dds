"""CSRF origin guard for unsafe browser requests."""

from __future__ import annotations

from dds_web.origin_guard import OriginGuardMiddleware
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _client() -> TestClient:
    app = FastAPI()
    app.add_middleware(OriginGuardMiddleware)

    @app.post("/mutate")
    async def mutate() -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app)


def test_same_origin_post_is_allowed() -> None:
    response = _client().post("/mutate", headers={"Origin": "http://testserver"})
    assert response.status_code == 200


def test_forwarded_host_is_used_behind_supervisor() -> None:
    response = _client().post(
        "/mutate",
        headers={
            "Origin": "http://127.0.0.1:8000",
            "Host": "127.0.0.1:45069",
            "X-Forwarded-Host": "127.0.0.1:8000",
        },
    )
    assert response.status_code == 200


def test_cross_origin_post_is_rejected() -> None:
    response = _client().post("/mutate", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


def test_api_client_without_origin_is_allowed() -> None:
    assert _client().post("/mutate").status_code == 200
