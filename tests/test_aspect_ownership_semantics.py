"""Ownership must use the same glob semantics as aspect slices."""

from __future__ import annotations

from pathlib import Path

from tools.check_aspects import load_catalog, owner_map


def test_ownership_matches_zero_or_more_directories() -> None:
    owners = owner_map(load_catalog())
    assert owners["dds_core/domain/models.py"] == "domain_contracts"
    assert owners["dds_core/application/scan/scan_orchestrator.py"] == "scan_indexing"
    assert owners["dds_web/static/js/app.js"] == "web_ui_shell"
    assert owners["tools/target_prepare_windows.ps1"] == "target_platform"
    for path in Path(__file__).resolve().parents[1].glob("tests/**/*.py"):
        relative = path.relative_to(Path(__file__).resolve().parents[1]).as_posix()
        assert relative in owners, relative
