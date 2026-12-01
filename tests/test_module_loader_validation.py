"""Валидация manifest и безопасного DROP TABLE в ModuleLoader."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from dds_core.application.module_loader import ModuleLoader
from dds_core.domain.models import ModuleManifest, ScanPhase


class _DB:
    def __init__(self) -> None:
        self.sql: list[str] = []

    def execute_write(self, sql, params=()):
        self.sql.append(sql)

    def execute(self, sql, params=()):
        return []

    def table_exists(self, name: str) -> bool:
        return True


def _manifest_file(tmp_path: Path, table: str) -> Path:
    module = tmp_path / "modules" / "sample"
    module.mkdir(parents=True)
    path = module / "manifest.json"
    path.write_text(
        json.dumps(
            {
                "module_name": "sample",
                "version": "1.0",
                "api_version": "1",
                "entry_point": "sample.Module",
                "scan_phase": "secondary",
                "managed_tables": [table],
                "data_version": 1,
            }
        )
    )
    return path


def test_invalid_managed_table_is_rejected(tmp_path: Path) -> None:
    path = _manifest_file(tmp_path, 'bad" ; DROP TABLE documents; --')
    loader = ModuleLoader(_DB(), str(tmp_path / "modules"))
    with pytest.raises(ValueError, match="Некорректное имя"):
        loader._parse_manifest(str(path))


def test_valid_managed_table_is_accepted(tmp_path: Path) -> None:
    path = _manifest_file(tmp_path, "module_data")
    loader = ModuleLoader(_DB(), str(tmp_path / "modules"))
    manifest = loader._parse_manifest(str(path))
    assert manifest.managed_tables == ["module_data"]


def test_scan_skips_manifest_with_invalid_table(tmp_path: Path) -> None:
    _manifest_file(tmp_path, "bad-name")
    loader = ModuleLoader(_DB(), str(tmp_path / "modules"))
    assert loader.scan_modules_directory() == []


def test_rollback_quotes_valid_table_and_ignores_invalid(tmp_path: Path) -> None:
    db = _DB()
    loader = ModuleLoader(db, "")
    manifest = ModuleManifest(
        module_name="sample",
        version="1.0",
        api_version="1",
        entry_point="sample.Module",
        scan_phase=ScanPhase.SECONDARY,
        managed_tables=["module_data"],
        data_version=1,
    )

    class _Module:
        def cleanup(self) -> None:
            raise RuntimeError("cleanup failed")

    loader._rollback_module(_Module(), manifest)
    assert db.sql == ['DROP TABLE IF EXISTS "module_data"']
