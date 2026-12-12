"""Тесты функций безопасности веб-слоя."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_web.documents import resolve_document_file
from dds_web.security import is_safe_redirect_path, should_use_secure_cookie


@pytest.mark.parametrize("path", ["/", "/search?q=x", "/document/abc"])
def test_safe_redirect_paths(path: str) -> None:
    assert is_safe_redirect_path(path)


@pytest.mark.parametrize(
    "path",
    ["", "https://evil.example", "//evil.example", "/\\evil.example", "javascript:alert(1)"],
)
def test_unsafe_redirect_paths(path: str) -> None:
    assert not is_safe_redirect_path(path)


def test_secure_cookie_detection() -> None:
    https = SimpleNamespace(
        headers={"X-Forwarded-Proto": "https"}, url=SimpleNamespace(scheme="http")
    )
    direct = SimpleNamespace(headers={}, url=SimpleNamespace(scheme="https"))
    http = SimpleNamespace(headers={}, url=SimpleNamespace(scheme="http"))
    assert should_use_secure_cookie(https)
    assert should_use_secure_cookie(direct)
    assert not should_use_secure_cookie(http)


def test_document_path_traversal_rejected(tmp_path: Path) -> None:
    rd = tmp_path / "rd"
    rd.mkdir()
    outside = tmp_path / "secret.pdf"
    outside.write_bytes(b"pdf")
    ctx = SimpleNamespace(rd_directory=str(rd))
    with pytest.raises(Exception) as exc:
        resolve_document_file(ctx, SimpleNamespace(file_path="../secret.pdf"))
    assert getattr(exc.value, "status_code", None) == 403


def test_document_missing_file(tmp_path: Path) -> None:
    ctx = SimpleNamespace(rd_directory=str(tmp_path))
    with pytest.raises(Exception) as exc:
        resolve_document_file(ctx, SimpleNamespace(file_path="missing.pdf"))
    assert getattr(exc.value, "status_code", None) == 404


class _NativeRepo:
    def __init__(self, path: str | None) -> None:
        self._path = path

    def for_doc(self, doc_id: str) -> tuple | None:
        return (doc_id, self._path, ".dwg", 1, "exact", 1.0) if self._path else None


def test_native_file_path(tmp_path: Path) -> None:
    from dds_web.documents import resolve_native_file

    rd = tmp_path / "rd"
    rd.mkdir()
    (rd / "drawing_NATIVE.dwg").write_bytes(b"dwg")
    ctx = SimpleNamespace(
        rd_directory=str(rd),
        native_file_repository=_NativeRepo("drawing_NATIVE.dwg"),
    )
    assert resolve_native_file(ctx, "doc") == (rd / "drawing_NATIVE.dwg").resolve()


def test_native_file_missing_and_traversal(tmp_path: Path) -> None:
    from dds_web.documents import resolve_native_file

    rd = tmp_path / "rd"
    rd.mkdir()
    ctx = SimpleNamespace(
        rd_directory=str(rd),
        native_file_repository=_NativeRepo("../secret.dwg"),
    )
    with pytest.raises(Exception) as exc:
        resolve_native_file(ctx, "doc")
    assert getattr(exc.value, "status_code", None) == 403
    ctx.native_file_repository = _NativeRepo(None)
    with pytest.raises(Exception) as exc:
        resolve_native_file(ctx, "doc")
    assert getattr(exc.value, "status_code", None) == 404


def test_security_settings_parse_and_canonical_client_ip() -> None:
    from dds_web.security import (
        SecuritySettings,
        client_ip,
        parse_security_settings,
        request_is_https,
    )

    settings = parse_security_settings(
        {
            "security": {
                "trusted_proxies": ["10.0.0.0/8"],
                "login_max_attempts": 3,
                "login_window_seconds": 60,
            }
        }
    )
    assert isinstance(settings, SecuritySettings)
    assert settings.login_max_attempts == 3
    trusted = SimpleNamespace(
        client=SimpleNamespace(host="10.1.2.3"),
        headers={
            "X-Real-IP": "203.0.113.9",
            "X-Forwarded-For": "198.51.100.77",
            "X-Forwarded-Proto": "https",
        },
        url=SimpleNamespace(scheme="http"),
    )
    untrusted = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.4"),
        headers={"X-Real-IP": "203.0.113.9", "X-Forwarded-For": "203.0.113.9"},
        url=SimpleNamespace(scheme="http"),
    )
    assert client_ip(trusted, settings) == "203.0.113.9"
    assert client_ip(untrusted, settings) == "198.51.100.4"
    # XFF must never override the canonical header.
    trusted.headers["X-Real-IP"] = "203.0.113.10"
    assert client_ip(trusted, settings) == "203.0.113.10"
    assert request_is_https(trusted, settings) is True
    assert request_is_https(untrusted, settings) is False


def test_internal_client_ip_header_is_loopback_only() -> None:
    from dds_web.security import client_ip

    loopback = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"X-DDS-Client-IP": "203.0.113.9"},
        url=SimpleNamespace(scheme="http"),
    )
    remote = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.4"),
        headers={"X-DDS-Client-IP": "203.0.113.9"},
        url=SimpleNamespace(scheme="http"),
    )
    assert client_ip(loopback) == "203.0.113.9"
    assert client_ip(remote) == "198.51.100.4"


def test_xff_spoof_is_ignored() -> None:
    import ipaddress

    from dds_web.security import SecuritySettings, client_ip

    settings = SecuritySettings(trusted_proxies=(ipaddress.ip_network("10.0.0.0/8"),))
    spoof = SimpleNamespace(
        client=SimpleNamespace(host="10.1.2.3"),
        headers={
            "X-Real-IP": "10.1.2.3",
            "X-Forwarded-For": "192.0.2.66, 203.0.113.9",
        },
        url=SimpleNamespace(scheme="http"),
    )
    assert client_ip(spoof, settings) == "10.1.2.3"


def test_login_rate_limiter() -> None:
    from dds_web.security import LoginRateLimiter

    limiter = LoginRateLimiter(max_attempts=2, window_seconds=60)
    assert limiter.allowed("1.2.3.4")
    limiter.record_failure("1.2.3.4")
    assert limiter.allowed("1.2.3.4")
    limiter.record_failure("1.2.3.4")
    assert not limiter.allowed("1.2.3.4")
    limiter.reset("1.2.3.4")
    assert limiter.allowed("1.2.3.4")


def test_security_headers_middleware() -> None:
    from dds_web.security import SecurityHeadersMiddleware, SecuritySettings
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)
    app.state.security_settings = SecuritySettings()

    @app.get("/ping")
    async def ping() -> dict[str, str]:
        return {"ok": "yes"}

    with TestClient(app, base_url="https://testserver") as client:
        response = client.get("/ping")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["strict-transport-security"].startswith("max-age=")


def test_security_config_rejects_bad_proxy(tmp_path: Path) -> None:
    from dds_web.bootstrap.config_contract import validate_config

    check = validate_config(
        {
            "dds": {"rd_directory": str(tmp_path)},
            "security": {"trusted_proxies": ["not-a-cidr"]},
        },
        str(tmp_path / "config.json"),
        check_paths=False,
    )
    assert not check.ok


def test_login_rate_limit_is_disabled_by_default() -> None:
    from dds_web.security import SecuritySettings

    assert SecuritySettings().login_max_attempts == 5


def test_hsts_behind_trusted_proxy_only() -> None:
    from dds_web.security import SecuritySettings, _scope_is_https

    trusted = SecuritySettings(
        trusted_proxies=(__import__("ipaddress").ip_network("127.0.0.1/32"),)
    )
    scope = {
        "scheme": "http",
        "client": ("127.0.0.1", 1234),
        "headers": [(b"x-forwarded-proto", b"https")],
    }
    assert _scope_is_https(scope, trusted)
    untrusted = SecuritySettings()
    assert not _scope_is_https(scope, untrusted)
    assert _scope_is_https({**scope, "scheme": "https"}, untrusted)


def test_client_ip_header_requires_supervisor_secret(monkeypatch) -> None:
    from dds_web.security import SecuritySettings, client_ip

    monkeypatch.setenv("DDS_SUPERVISOR_CLIENT_IP_SECRET", "shared")
    request = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"X-DDS-Client-IP": "203.0.113.9"},
    )
    assert client_ip(request, SecuritySettings()) == "127.0.0.1"
    request.headers["X-DDS-Client-IP-Secret"] = "shared"
    assert client_ip(request, SecuritySettings()) == "203.0.113.9"


def test_zero_login_attempts_is_safe_by_default(monkeypatch) -> None:
    from dds_web.security import SecuritySettings, parse_security_settings

    monkeypatch.delenv("DDS_ALLOW_INSECURE_LOGIN", raising=False)
    assert parse_security_settings({"security": {"login_max_attempts": 0}}).login_max_attempts == 5
    monkeypatch.setenv("DDS_ALLOW_INSECURE_LOGIN", "1")
    assert parse_security_settings({"security": {"login_max_attempts": 0}}).login_max_attempts == 0
    assert SecuritySettings().login_max_attempts == 5
