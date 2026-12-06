"""OpenAPI security/scheme contract for the DDS API."""

from __future__ import annotations

from typing import Any

from dds_web.auth import SESSION_COOKIE_NAME
from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

_PUBLIC_PREFIXES = (
    "/api/healthz",
    "/api/readyz",
    "/api/auth/login",
    "/api/auth/logout",
)


def install_openapi_contract(app: FastAPI) -> None:
    def custom_openapi() -> dict[str, Any]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = get_openapi(
            title=app.title,
            version=app.version,
            description=app.description,
            routes=app.routes,
        )
        components = schema.setdefault("components", {})
        components.setdefault("securitySchemes", {}).update(
            {
                "sessionCookie": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": SESSION_COOKIE_NAME,
                },
                "bearerAuth": {"type": "http", "scheme": "bearer"},
            }
        )
        for path, operations in schema.get("paths", {}).items():
            if not path.startswith("/api/") or any(
                path == prefix or path.startswith(prefix + "/")
                for prefix in _PUBLIC_PREFIXES
            ):
                continue
            for operation in operations.values():
                if isinstance(operation, dict):
                    operation["security"] = [{"sessionCookie": []}, {"bearerAuth": []}]
        app.openapi_schema = schema
        return schema

    app.openapi = custom_openapi  # type: ignore[method-assign]
