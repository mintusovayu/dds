"""Supervisor admin actions must fail closed without the action token."""

from __future__ import annotations

from types import SimpleNamespace

from dds_web.bootstrap.supervisor import _Handler


def _handler(header: str | None) -> SimpleNamespace:
    headers = {} if header is None else {"X-DDS-Supervisor-Token": header}
    return SimpleNamespace(
        headers=headers,
        client_address=("127.0.0.1", 12345),
    )


def test_unset_token_denies_even_loopback(monkeypatch) -> None:
    monkeypatch.delenv("DDS_SUPERVISOR_ACTION_TOKEN", raising=False)
    assert _Handler._action_allowed(_handler(None)) is False
    assert _Handler._action_allowed(_handler("anything")) is False


def test_missing_or_wrong_token_denied(monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "correct-token")
    assert _Handler._action_allowed(_handler(None)) is False
    assert _Handler._action_allowed(_handler("wrong-token")) is False


def test_correct_token_allowed(monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "correct-token")
    assert _Handler._action_allowed(_handler("correct-token")) is True


def test_supervisor_canonical_client_ip_ignores_forwarded_chain(monkeypatch) -> None:
    from dds_web.bootstrap.supervisor_http import _canonical_client_ip

    monkeypatch.setenv("DDS_TRUSTED_PROXY_CIDRS", "127.0.0.1/32,::1/128")
    assert _canonical_client_ip("127.0.0.1", {"X-Real-IP": "203.0.113.9"}) == "203.0.113.9"
    assert _canonical_client_ip("127.0.0.1", {"X-Real-IP": "not-an-ip"}) == "127.0.0.1"
    assert _canonical_client_ip("198.51.100.4", {"X-Real-IP": "203.0.113.9"}) == "198.51.100.4"
    assert (
        _canonical_client_ip(
            "127.0.0.1",
            {"X-Real-IP": "203.0.113.9", "X-Forwarded-For": "192.0.2.66"},
        )
        == "203.0.113.9"
    )


def test_token_file_with_group_access_is_denied(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace

    token_file = tmp_path / "supervisor-token.txt"
    token_file.write_text("correct-token", encoding="utf-8")
    token_file.chmod(0o644)
    monkeypatch.delenv("DDS_SUPERVISOR_ACTION_TOKEN", raising=False)
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN_FILE", str(token_file))
    handler = SimpleNamespace(
        headers={"X-DDS-Supervisor-Token": "correct-token"},
        client_address=("127.0.0.1", 12345),
    )
    assert _Handler._action_allowed(handler) is False
    token_file.chmod(0o600)
    assert _Handler._action_allowed(handler) is True
