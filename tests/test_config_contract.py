"""Контракт config.json: версия, пути и runtime-переопределения."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_core.domain import config as core_config
from dds_web.bootstrap.config_contract import (
    ConfigError,
    apply_runtime_overrides,
    format_check,
    resolve_config_paths,
    resolve_path_value,
    validate_config,
)


def _config(tmp_path: Path, **dds: object) -> dict:
    base = {
        "rd_directory": str(tmp_path / "rd"),
        "db_path": "data/dds.db",
        "log_directory": "logs",
        "modules_directory": "modules",
        "tqr_registry_path": "docs/registry.xlsx",
        "reference_data_path": "docs/references.json",
    }
    base.update(dds)
    return {"config_version": 1, "dds": base}


def test_relative_paths_resolve_from_config_dir(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.chdir(other)

    resolved = resolve_config_paths(_config(tmp_path), str(config_path))["dds"]

    assert resolved["db_path"] == str(tmp_path / "data" / "dds.db")
    assert resolved["log_directory"] == str(tmp_path / "logs")
    assert resolved["rd_directory"] == str(tmp_path / "rd")
    assert resolved["modules_directory"] == str(tmp_path / "modules")
    assert resolved["tqr_registry_path"] == str(tmp_path / "docs" / "registry.xlsx")
    assert resolved["reference_data_path"] == str(tmp_path / "docs" / "references.json")


def test_absolute_and_memory_paths_are_preserved(tmp_path: Path) -> None:
    absolute = tmp_path / "absolute.db"
    resolved = resolve_config_paths(
        {"dds": {"db_path": str(absolute)}}, str(tmp_path / "config.json")
    )["dds"]
    assert resolved["db_path"] == str(absolute)

    memory = resolve_config_paths({"dds": {"db_path": ":memory:"}}, str(tmp_path / "config.json"))[
        "dds"
    ]
    assert memory["db_path"] == ":memory:"


def test_default_paths_are_rooted_at_config_dir(tmp_path: Path) -> None:
    resolved = resolve_config_paths({}, str(tmp_path / "config.json"))["dds"]
    assert resolved["db_path"] == str(tmp_path / "dds_base" / "dds_database.db")
    assert resolved["log_directory"] == str(tmp_path / "dds_logs")
    assert resolved["modules_directory"] == str(tmp_path / "dds_modules")


def test_resolve_path_value_relative(tmp_path: Path) -> None:
    assert resolve_path_value("logs", str(tmp_path / "config.json")) == str(tmp_path / "logs")
    assert resolve_path_value(str(tmp_path / "x"), str(tmp_path / "c.json")) == str(tmp_path / "x")


def test_validation_requires_rd(tmp_path: Path) -> None:
    check = validate_config({"dds": {}}, str(tmp_path / "config.json"), check_paths=False)
    assert not check.ok
    assert any("rd_directory" in error for error in check.errors)


def test_validation_reports_bad_paths(tmp_path: Path) -> None:
    (tmp_path / "rd").mkdir()
    config = _config(tmp_path, db_path="missing-parent/db.sqlite")
    check = validate_config(config, str(tmp_path / "config.json"), check_paths=True)
    # missing-parent is created by preflight, so this is not an error.
    assert check.ok
    assert (tmp_path / "missing-parent").is_dir()
    assert (tmp_path / "logs").is_dir()


def test_validation_rejects_missing_rd(tmp_path: Path) -> None:
    config = _config(tmp_path, rd_directory="missing-rd")
    check = validate_config(config, str(tmp_path / "config.json"))
    assert not check.ok
    assert any("Каталог РД" in error for error in check.errors)


def test_unsupported_config_version(tmp_path: Path) -> None:
    config = _config(tmp_path)
    config["config_version"] = 99
    check = validate_config(config, str(tmp_path / "config.json"), check_paths=False)
    assert not check.ok
    assert any("версия config" in error for error in check.errors)


def test_invalid_port(tmp_path: Path) -> None:
    config = _config(tmp_path, port=70000)
    check = validate_config(config, str(tmp_path / "config.json"), check_paths=False)
    assert not check.ok
    assert any("port" in error for error in check.errors)


def test_runtime_overrides_apply(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(core_config, "SCAN_EXTRACT_WORKERS", 12)
    warnings = apply_runtime_overrides({"runtime": {"scan_extract_workers": 3, "unknown": 1}})
    assert core_config.SCAN_EXTRACT_WORKERS == 3
    assert warnings and "unknown" in warnings[0]


def test_runtime_override_validation(tmp_path: Path) -> None:
    check = validate_config(
        {"runtime": {"scan_extract_workers": 0}, "dds": {"rd_directory": str(tmp_path)}},
        str(tmp_path / "config.json"),
        check_paths=False,
    )
    assert not check.ok
    with pytest.raises(ConfigError):
        apply_runtime_overrides({"runtime": {"scan_extract_workers": -1}})


def test_format_check_contains_ok(tmp_path: Path) -> None:
    check = validate_config(
        {"dds": {"rd_directory": str(tmp_path)}},
        str(tmp_path / "config.json"),
        check_paths=False,
    )
    assert "OK" in format_check(check)


def test_cli_validate_config_resolves_relative_paths(tmp_path: Path) -> None:
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    rd = tmp_path / "rd"
    rd.mkdir()
    config = {
        "config_version": 1,
        "dds": {
            "rd_directory": "rd",
            "db_path": "data/dds.db",
            "log_directory": "logs",
            "modules_directory": "modules",
        },
    }
    config_path = tmp_path / "config.json"
    config_path.write_text(__import__("json").dumps(config), encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    result = subprocess.run(
        [
            sys.executable,
            str(root / "run.py"),
            "--validate-config",
            "--config",
            str(config_path),
        ],
        cwd=other,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert f"db_path = {tmp_path / 'data' / 'dds.db'}" in result.stdout
    assert f"log_directory = {tmp_path / 'logs'}" in result.stdout


def test_cli_validate_config_fails_without_rd(tmp_path: Path) -> None:
    import subprocess
    import sys

    root = Path(__file__).resolve().parents[1]
    config_path = tmp_path / "config.json"
    config_path.write_text('{"dds": {"rd_directory": "missing"}}', encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            str(root / "run.py"),
            "--validate-config",
            "--config",
            str(config_path),
        ],
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 1
    assert "Каталог РД" in result.stdout


def test_backup_keep_validation(tmp_path: Path) -> None:
    valid = validate_config(
        {"dds": {"rd_directory": str(tmp_path), "backup_keep": 30}},
        str(tmp_path / "config.json"),
        check_paths=False,
    )
    assert valid.ok
    invalid = validate_config(
        {"dds": {"rd_directory": str(tmp_path), "backup_keep": -1}},
        str(tmp_path / "config.json"),
        check_paths=False,
    )
    assert not invalid.ok


def test_runtime_auto_workers_scale_to_cpu(monkeypatch) -> None:
    import os

    monkeypatch.setattr(os, "cpu_count", lambda: 2)
    monkeypatch.setattr(core_config, "SCAN_EXTRACT_WORKERS", 12)
    monkeypatch.setattr(core_config, "SCAN_HASH_WORKERS", 16)
    monkeypatch.setattr(core_config, "SCAN_EXECUTOR_MAX_WORKERS", 32)
    monkeypatch.setattr(core_config, "API_EXECUTOR_MAX_WORKERS", 32)
    apply_runtime_overrides(
        {
            "runtime": {
                "scan_extract_workers": "auto",
                "scan_hash_workers": "auto",
                "scan_executor_max_workers": "auto",
                "api_executor_max_workers": "auto",
            }
        }
    )
    assert core_config.SCAN_EXTRACT_WORKERS == 1
    assert core_config.SCAN_HASH_WORKERS == 4
    assert core_config.SCAN_EXECUTOR_MAX_WORKERS == 8
    assert core_config.API_EXECUTOR_MAX_WORKERS == 8


def test_runtime_auto_validation(tmp_path: Path) -> None:
    check = validate_config(
        {"dds": {"rd_directory": str(tmp_path)}, "runtime": {"scan_extract_workers": "auto"}},
        str(tmp_path / "config.json"),
        check_paths=False,
    )
    assert check.ok


def test_runtime_strict_layout_is_known_boolean(tmp_path: Path) -> None:
    config = {
        "dds": {"rd_directory": str(tmp_path)},
        "runtime": {"strict_layout": True},
    }
    check = validate_config(config, "config.json", check_paths=False)
    assert check.ok, check.errors
    assert not any("strict_layout" in warning for warning in check.warnings)
    bad = {**config, "runtime": {"strict_layout": "yes"}}
    invalid = validate_config(bad, "config.json", check_paths=False)
    assert not invalid.ok
