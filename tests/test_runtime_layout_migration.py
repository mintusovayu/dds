"""Legacy runtime directories migrate safely on Linux startup."""

from __future__ import annotations

from pathlib import Path

from dds_web.bootstrap.runtime_layout import migrate_legacy_layout


def test_legacy_dirs_are_renamed(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "tools").mkdir()
    assert migrate_legacy_layout(tmp_path) == ["assets->dds_assets", "tools->dds_tools"]
    assert (tmp_path / "dds_assets").is_dir()
    assert (tmp_path / "dds_tools").is_dir()


def test_conflict_is_not_silently_overwritten(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "dds_assets").mkdir()
    assert migrate_legacy_layout(tmp_path) == []
    assert (tmp_path / "assets").is_dir()
