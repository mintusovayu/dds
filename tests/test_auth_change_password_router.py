"""Contract tests for the self-service password-change endpoint."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from dds_web.auth import SESSION_COOKIE_NAME, AuthService
from dds_web.context import AuthActionDeps, get_auth_action_deps
from dds_web.routers.auth import router
from dds_web.security import LoginRateLimiter
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _Bus:
    def publish(self, _event) -> None:
        pass


def _client() -> tuple[TestClient, AuthService, ThreadPoolExecutor]:
    auth = AuthService(session_ttl_seconds=60)
    auth.add_user("alice", "AlicePass123!")
    auth.add_user("bob", "BobPass12345!")
    executor = ThreadPoolExecutor(max_workers=1)
    app = FastAPI()
    app.state.auth_service = auth
    app.state.login_rate_limiter = LoginRateLimiter(max_attempts=3, window_seconds=60)
    app.include_router(router)
    app.dependency_overrides[get_auth_action_deps] = lambda: AuthActionDeps(
        api_executor=executor, event_bus=_Bus()
    )
    return TestClient(app), auth, executor


def _login(client: TestClient, username: str, password: str) -> str:
    token = client.app.state.auth_service.login(username, password)
    client.cookies.set(SESSION_COOKIE_NAME, token)
    return token


def test_cannot_change_another_users_password() -> None:
    client, _auth, executor = _client()
    try:
        _login(client, "alice", "AlicePass123!")
        response = client.post(
            "/auth/change-password",
            json={
                "username": "bob",
                "old_password": "BobPass12345!",
                "new_password": "BobPass67890!",
            },
        )
        assert response.status_code == 403
    finally:
        executor.shutdown(wait=True)


def test_unknown_and_wrong_password_are_indistinguishable() -> None:
    client, _auth, executor = _client()
    try:
        _login(client, "alice", "AlicePass123!")
        wrong = client.post(
            "/auth/change-password",
            json={
                "username": "alice",
                "old_password": "wrong-password",
                "new_password": "AlicePass67890!",
            },
        )
        missing = client.post(
            "/auth/change-password",
            json={
                "username": "alice",
                "old_password": "another-wrong",
                "new_password": "AlicePass67890!",
            },
        )
        assert wrong.status_code == missing.status_code == 400
        assert wrong.json()["detail"] == missing.json()["detail"] == "Неверный логин или пароль."
    finally:
        executor.shutdown(wait=True)


def test_self_change_revokes_other_sessions() -> None:
    client, auth, executor = _client()
    try:
        current = _login(client, "alice", "AlicePass123!")
        other = auth.create_session_for_user("alice")
        response = client.post(
            "/auth/change-password",
            json={
                "username": "alice",
                "old_password": "AlicePass123!",
                "new_password": "AlicePass67890!",
            },
        )
        assert response.status_code == 200
        assert auth.validate_session(current) is not None
        assert other is not None
        assert auth.validate_session(other) is None
    finally:
        executor.shutdown(wait=True)
