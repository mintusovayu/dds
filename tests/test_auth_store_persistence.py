"""Persistent auth store must survive a web-worker restart."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.sqlite_auth_store import SqliteAuthStore
from dds_web.auth import AuthService


def test_session_and_user_survive_restart(tmp_path: Path) -> None:
    path = tmp_path / "auth.sqlite"
    store = SqliteAuthStore(path)
    service = AuthService(session_ttl_seconds=60, store=store)
    service.add_user("admin", "SecurePass1234!")
    token = service.create_session_for_user("admin")
    assert token
    service2 = AuthService(session_ttl_seconds=60, store=SqliteAuthStore(path))
    session = service2.validate_session(token)
    assert session is not None
    assert session.username == "admin"
    assert service2.user_exists("admin")


def test_expired_sessions_are_removed_from_store(tmp_path: Path) -> None:
    path = tmp_path / "auth.sqlite"
    store = SqliteAuthStore(path)
    service = AuthService(session_ttl_seconds=60, store=store)
    service.add_user("admin", "SecurePass1234!")
    token = service.create_session_for_user("admin")
    assert token
    assert store.cleanup_sessions(10**12) >= 1
    assert store.get_session(token) is None
