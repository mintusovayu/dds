"""Static contracts for the P4 network runbook and scripts."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
P4 = ROOT / "scripts" / "p4"


def test_p4_scripts_and_caddy_contract() -> None:
    for name in (
        "p4-preflight.ps1",
        "p4-caddy-setup.ps1",
        "p4-rollback.ps1",
        "p4-verify.sh",
        "Caddyfile.template",
    ):
        assert (P4 / name).is_file(), name
    caddy = (P4 / "Caddyfile.template").read_text(encoding="utf-8")
    assert "tls internal" in caddy
    assert "127.0.0.1:8000" in caddy
    assert "flush_interval -1" in caddy
    assert "X-Real-IP" in caddy
    assert "X-Forwarded-Proto https" in caddy
    assert "max_size 100MB" in caddy


def test_p4_setup_hardens_loopback_and_token() -> None:
    setup = (P4 / "p4-caddy-setup.ps1").read_text(encoding="utf-8")
    for marker in (
        "$cfg.dds.host = '127.0.0.1'",
        "trusted_proxies",
        "DDS_SUPERVISOR_ALLOW_REMOTE",
        "DDS_SUPERVISOR_ACTION_TOKEN_FILE",
        "supervisor-token.txt",
        "Get-NetFirewallRule",
        "DDS block direct 8000",
        "New-Service",
        "config.json.pre-p4-",
    ):
        assert marker in setup, marker
    assert "DDS_SUPERVISOR_ACTION_TOKEN=" not in setup


def test_p4_preflight_uses_public_ready_status_and_backup_schema() -> None:
    preflight = (P4 / "p4-preflight.ps1").read_text(encoding="utf-8")
    assert "backup-has-schema" in preflight
    assert "backup-documents-current" not in preflight
    assert "ready.schema_version" not in preflight
    assert "quick_check" in preflight
    assert "127.0.0.1" in preflight
    assert "port-8000-listening" in preflight


def test_p4_rollback_restores_http_config() -> None:
    rollback = (P4 / "p4-rollback.ps1").read_text(encoding="utf-8")
    assert "config.json.pre-p4-*" in rollback
    assert "DDS_SUPERVISOR_ALLOW_REMOTE" in rollback
    assert "DDS HTTPS 443" in rollback
    assert "DDS block direct 8000" in rollback
    assert "DDSProxy" in rollback
