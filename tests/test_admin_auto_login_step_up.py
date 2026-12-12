"""Admin accounts must not receive an IP auto-login session."""

from __future__ import annotations

import ipaddress

from dds_web.auth_models import UserRole
from dds_web.auto_login import AutoLoginConfig, auto_login_middleware
from dds_web.security import SecuritySettings
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _User:
    def __init__(self, role: UserRole) -> None:
        self.role = role


class _Auth:
    session_ttl = 60

    def __init__(self) -> None:
        self.roles = {"admin": UserRole.ADMIN, "user": UserRole.USER}

    def validate_session(self, token: str) -> None:
        return None

    def create_session_for_user(self, username: str, is_auto: bool = False) -> str:
        return "auto-token"

    def user_exists(self, username: str) -> bool:
        return username in self.roles

    def get_user_role(self, username: str) -> UserRole | None:
        return self.roles.get(username)

    def logout(self, token: str) -> None:
        return None


def _app(role: UserRole) -> FastAPI:
    app = FastAPI()
    app.state.auto_login_config = AutoLoginConfig(
        enabled=True,
        allowed_networks=(ipaddress.ip_network("203.0.113.0/24"),),
        ip_user_map={"203.0.113.9": "admin" if role is UserRole.ADMIN else "user"},
    )
    app.state.auth_service = _Auth()
    app.state.event_bus = type("Bus", (), {"publish": lambda _self, _event: None})()
    app.state.security_settings = SecuritySettings()
    app.middleware("http")(auto_login_middleware)

    @app.get("/page")
    async def page() -> dict[str, str]:
        return {"ok": "yes"}

    return app


def test_admin_ip_auto_login_is_denied() -> None:
    with TestClient(
        _app(UserRole.ADMIN), client=("127.0.0.1", 50000), base_url="http://testserver"
    ) as client:
        response = client.get("/page", headers={"X-DDS-Client-IP": "203.0.113.9"})
    assert response.status_code == 200
    assert response.cookies.get("dds_session_token") is None


def test_regular_user_ip_auto_login_still_works() -> None:
    with TestClient(
        _app(UserRole.USER), client=("127.0.0.1", 50000), base_url="http://testserver"
    ) as client:
        response = client.get("/page", headers={"X-DDS-Client-IP": "203.0.113.9"})
    assert response.status_code == 200
    assert response.cookies.get("dds_session_token") == "auto-token"
