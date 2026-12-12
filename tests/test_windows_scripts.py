"""Static contracts for Windows deployment scripts."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


def test_clean_install_script_creates_runtime_layout() -> None:
    text = _read("deploy/windows/install.ps1")
    for fragment in (
        "clean install requires an empty target",
        "-m venv",
        "pip install -r",
        "dds_tools",
        "dds_base",
        "dds_logs",
        "config.json.example",
        "--validate-config",
        "Remove-Item -LiteralPath $legacyTools",
        "-m venv",
    ):
        assert fragment in text


def test_windows_backup_script_is_root_relative() -> None:
    text = _read("deploy/windows/dds-backup.ps1")
    assert "$PSScriptRoot" in text
    assert "C:\\DDS" not in text
    assert "dds_tools\\dds_backup_job.py" in text


def test_p4_scripts_do_not_use_removed_public_readyz_fields() -> None:
    for name in ("p4-preflight.ps1", "p4-caddy-setup.ps1", "p4-rollback.ps1"):
        text = _read("scripts/p4/" + name)
        assert "ready.schema_version" not in text
        assert "ready.documents" not in text
        assert "schema is not 32" not in text


def test_target_prepare_handles_trimmed_assets_and_docs() -> None:
    text = _read("tools/target_prepare_windows.ps1")
    assert "if (Test-Path -LiteralPath (Join-Path $stage 'assets'))" in text
    assert "default_references.json" in text
    assert "@('docs', 'dds_docs')" in text
    assert "dds-<version>.zip" in text
    assert "previous DDS runtime not found" in text
    assert "initial admin password" in text
    assert "clean installation" in text
    assert "dds_logs" in text
    assert "configCreated" in text
