"""Общий auth-store для multi-worker."""

from __future__ import annotations

from dds_core.infrastructure.sqlite_auth_store import SqliteAuthStore
from dds_web.auth_models import UserRole
from dds_web.auth_service import AuthService


def test_users_and_sessions_are_shared_between_services(tmp_path) -> None:
    store = SqliteAuthStore(tmp_path / "auth.sqlite")
    first = AuthService(session_ttl_seconds=3600, store=store)
    second = AuthService(session_ttl_seconds=3600, store=store)
    try:
        first.add_user("alice", "StrongPassw0rd!", UserRole.USER)
        assert second.user_exists("alice")

        token = first.login("alice", "StrongPassw0rd!")
        session = second.validate_session(token)
        assert session is not None
        assert session.username == "alice"

        second.change_password("alice", "StrongPassw0rd!", "NewStrongPassw0rd!")
        assert first.login("alice", "NewStrongPassw0rd!")

        second.logout(token)
        assert first.validate_session(token) is None
    finally:
        store.close()


def test_cleanup_expired_sessions_shared(tmp_path) -> None:
    store = SqliteAuthStore(tmp_path / "auth.sqlite")
    first = AuthService(session_ttl_seconds=-1, store=store)
    second = AuthService(session_ttl_seconds=-1, store=store)
    try:
        first.add_user("bob", "StrongPassw0rd!", UserRole.USER)
        token = first.login("bob", "StrongPassw0rd!")
        assert second.validate_session(token) is None
        first.create_session_for_user("bob")
        assert second.cleanup_expired_sessions() >= 1
    finally:
        store.close()
