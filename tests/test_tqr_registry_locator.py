"""Автопоиск и приоритет пути реестра TQR."""

from __future__ import annotations

import os
from pathlib import Path

from dds_core.infrastructure.tqr_registry_importer import find_tqr_registry


def _touch(path: Path, mtime: int) -> Path:
    path.write_bytes(b"x")
    os.utime(path, (mtime, mtime))
    return path


def test_configured_path_has_priority(tmp_path: Path) -> None:
    configured = _touch(tmp_path / "custom.xlsx", 100)
    _touch(tmp_path / "Реестр TQR сводный.xlsx", 200)
    assert find_tqr_registry(str(configured), [tmp_path]) == configured


def test_newest_matching_xlsx_is_selected(tmp_path: Path) -> None:
    old = _touch(tmp_path / "TQR-old.xlsx", 100)
    new = _touch(tmp_path / "Реестр TQR новейший.xlsx", 300)
    _touch(tmp_path / "other.xlsx", 400)
    _touch(tmp_path / "~$TQR.lock.xlsx", 500)
    assert find_tqr_registry(None, [tmp_path]) == new
    assert old != new


def test_missing_configured_file_falls_back_to_search(tmp_path: Path) -> None:
    candidate = _touch(tmp_path / "TQR.xlsx", 100)
    assert find_tqr_registry(str(tmp_path / "missing.xlsx"), [tmp_path]) == candidate


def test_no_candidates_returns_none(tmp_path: Path) -> None:
    (tmp_path / "not-a-registry.txt").write_text("x")
    assert find_tqr_registry(None, [tmp_path]) is None
