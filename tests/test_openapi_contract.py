"""OpenAPI declares auth schemes and protects private API operations."""

from __future__ import annotations

from dds_web.openapi_contract import install_openapi_contract
from fastapi import FastAPI


def _app() -> FastAPI:
    app = FastAPI(title="x", version="1.2.46")

    @app.get("/api/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/documents")
    async def documents() -> list[str]:
        return []

    install_openapi_contract(app)
    return app


def test_security_schemes_are_declared() -> None:
    schema = _app().openapi()
    schemes = schema["components"]["securitySchemes"]
    assert schemes["sessionCookie"]["in"] == "cookie"
    assert schemes["bearerAuth"]["scheme"] == "bearer"


def test_private_operation_has_security() -> None:
    schema = _app().openapi()
    assert schema["paths"]["/api/documents"]["get"]["security"] == [
        {"sessionCookie": []},
        {"bearerAuth": []},
    ]
    assert "security" not in schema["paths"]["/api/healthz"]["get"]
