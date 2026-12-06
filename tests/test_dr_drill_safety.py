"""DR drill must not recursively delete an arbitrary non-empty directory."""

from __future__ import annotations

from pathlib import Path

from tools import dr_drill


def test_non_empty_workdir_requires_force(tmp_path: Path) -> None:
    marker = tmp_path / "keep.txt"
    marker.write_text("do not delete", encoding="utf-8")
    assert dr_drill.main(["--workdir", str(tmp_path)]) == 2
    assert marker.read_text(encoding="utf-8") == "do not delete"
