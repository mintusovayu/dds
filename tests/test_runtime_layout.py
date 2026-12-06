"""Runtime directory naming policy tests."""

from __future__ import annotations

from pathlib import Path

from dds_web.bootstrap.runtime_layout import runtime_layout_errors


def _layout(root: Path, names: tuple[str, ...]) -> None:
    for name in names:
        (root / name).mkdir(parents=True, exist_ok=True)


def test_required_runtime_directories_pass(tmp_path: Path) -> None:
    _layout(tmp_path, ("dds_assets", "dds_tools", "dds_base", "dds_logs"))
    assert runtime_layout_errors(tmp_path) == []


def test_legacy_directories_are_reported(tmp_path: Path) -> None:
    _layout(tmp_path, ("assets", "tools", "dds_base", "dds_logs"))
    errors = runtime_layout_errors(tmp_path)
    assert any("legacy directory 'assets'" in error for error in errors)
    assert any("legacy directory 'tools'" in error for error in errors)
    assert any("dds_assets" in error for error in errors)
    assert any("dds_tools" in error for error in errors)


def test_missing_required_directory_is_reported(tmp_path: Path) -> None:
    _layout(tmp_path, ("dds_assets", "dds_base", "dds_logs"))
    assert runtime_layout_errors(tmp_path) == [
        "required runtime directory is missing: dds_tools"
    ]
