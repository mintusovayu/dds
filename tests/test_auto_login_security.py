"""Auto-login must use the canonical client IP, never spoofed headers."""

from __future__ import annotations

import ipaddress

from dds_web.auth_models import UserRole
from dds_web.auto_login import AutoLoginConfig, auto_login_middleware
from dds_web.security import SecuritySettings
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _Auth:
    session_ttl = 60

    def validate_session(self, token):
        return None

    def create_session_for_user(self, username, is_auto=False):
        return "auto-token"

    def user_exists(self, username: str) -> bool:
        return username == "user"

    def get_user_role(self, username: str):
        return UserRole.USER

    def logout(self, token):
        return None


def _app() -> FastAPI:
    app = FastAPI()
    app.state.auto_login_config = AutoLoginConfig(
        enabled=True,
        allowed_networks=(ipaddress.ip_network("203.0.113.0/24"),),
        ip_user_map={"203.0.113.9": "user"},
    )
    app.state.auth_service = _Auth()
    app.state.event_bus = type("Bus", (), {"publish": lambda _self, _event: None})()
    app.state.security_settings = SecuritySettings()
    app.middleware("http")(auto_login_middleware)

    @app.get("/page")
    async def page() -> dict[str, str]:
        return {"ok": "yes"}

    return app


def test_loopback_internal_header_enables_auto_login() -> None:
    with TestClient(_app(), client=("127.0.0.1", 50000), base_url="http://testserver") as client:
        response = client.get("/page", headers={"X-DDS-Client-IP": "203.0.113.9"})
    assert response.status_code == 200
    assert response.cookies.get("dds_session_token") == "auto-token"


def test_remote_spoofed_header_does_not_enable_auto_login() -> None:
    with TestClient(_app(), client=("198.51.100.4", 50000), base_url="http://testserver") as client:
        response = client.get(
            "/page",
            headers={
                "X-DDS-Client-IP": "203.0.113.9",
                "X-Forwarded-For": "203.0.113.9",
                "X-Real-IP": "203.0.113.9",
            },
        )
    assert response.status_code == 200
    assert response.cookies.get("dds_session_token") is None
