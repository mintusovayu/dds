"""Тесты FastAPI-зависимостей аутентификации."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from dds_web.auth import (
    LoginRequiredException,
    Session,
    UserRole,
    extract_all_tokens,
    extract_token,
    get_current_user,
    get_optional_session,
    require_admin,
    require_admin_page,
    require_login,
)
from fastapi import HTTPException


def _session(role: UserRole = UserRole.USER) -> Session:
    return Session(
        token="t",
        username="user",
        role=role,
        created_at=0,
        expires_at=10**12,
    )


class _Auth:
    def __init__(self, session: Session | None) -> None:
        self._session = session

    def validate_session(self, token: str) -> Session | None:
        return self._session if token == "valid" else None


def _request(
    *,
    headers: dict[str, str] | None = None,
    cookies: dict[str, str] | None = None,
    injected: str | None = None,
    path: str = "/page",
) -> Any:
    state = SimpleNamespace()
    if injected is not None:
        state.auto_login_token = injected
    return SimpleNamespace(
        headers=headers or {},
        cookies=cookies or {},
        state=state,
        url=SimpleNamespace(path=path),
    )


def test_extract_all_tokens_bearer_then_cookie() -> None:
    request = _request(
        headers={"Authorization": "Bearer bearer-token"},
        cookies={"dds_session_token": "cookie-token"},
    )
    assert extract_all_tokens(request) == ["bearer-token", "cookie-token"]


def test_extract_all_tokens_ignores_non_bearer() -> None:
    request = _request(headers={"Authorization": "Basic x"})
    assert extract_all_tokens(request) == []


def test_extract_token_prefers_auto_login_injection() -> None:
    request = _request(
        headers={"Authorization": "Bearer bearer-token"},
        cookies={"dds_session_token": "cookie-token"},
        injected="auto-token",
    )
    assert extract_token(request) == "auto-token"


def test_extract_token_empty() -> None:
    assert extract_token(_request()) is None


def test_get_current_user_missing_token() -> None:
    with pytest.raises(HTTPException) as exc:
        get_current_user(_request(), auth=_Auth(None))
    assert exc.value.status_code == 401


def test_get_current_user_invalid_session() -> None:
    request = _request(headers={"Authorization": "Bearer invalid"})
    with pytest.raises(HTTPException) as exc:
        get_current_user(request, auth=_Auth(None))
    assert exc.value.status_code == 401


def test_get_current_user_valid() -> None:
    request = _request(headers={"Authorization": "Bearer valid"})
    session = get_current_user(request, auth=_Auth(_session()))
    assert session.username == "user"


def test_require_admin_allows_admin() -> None:
    admin = _session(UserRole.ADMIN)
    assert require_admin(session=admin) is admin


def test_require_admin_rejects_user() -> None:
    with pytest.raises(HTTPException) as exc:
        require_admin(session=_session(UserRole.USER))
    assert exc.value.status_code == 403


def test_optional_session_none_or_invalid() -> None:
    assert get_optional_session(_request(), auth=_Auth(None)) is None


def test_optional_session_valid() -> None:
    request = _request(cookies={"dds_session_token": "valid"})
    assert get_optional_session(request, auth=_Auth(_session())) is not None


def test_require_login_missing_token_redirects() -> None:
    with pytest.raises(LoginRequiredException) as exc:
        require_login(_request(path="/doc/1"), auth=_Auth(None))
    assert exc.value.redirect_path == "/doc/1"


def test_require_login_invalid_session_redirects() -> None:
    request = _request(headers={"Authorization": "Bearer invalid"}, path="/doc/2")
    with pytest.raises(LoginRequiredException) as exc:
        require_login(request, auth=_Auth(None))
    assert exc.value.redirect_path == "/doc/2"


def test_require_login_valid() -> None:
    request = _request(headers={"Authorization": "Bearer valid"})
    assert require_login(request, auth=_Auth(_session())).username == "user"


def test_require_admin_page() -> None:
    admin = _session(UserRole.ADMIN)
    assert require_admin_page(session=admin) is admin
    with pytest.raises(HTTPException) as exc:
        require_admin_page(session=_session(UserRole.USER))
    assert exc.value.status_code == 403
