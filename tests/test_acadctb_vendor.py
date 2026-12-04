"""Vendored ezdxf CTB/STB reader (MIT) smoke test."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure import acadctb


def test_ctb_roundtrip(tmp_path: Path) -> None:
    table = acadctb.new_ctb()
    table.description = "DDS test"
    table[1].color = (1, 2, 3)
    table[1].set_lineweight(0.25)
    path = tmp_path / "test.ctb"
    table.save(str(path))
    loaded = acadctb.load(str(path))
    assert loaded.description == "DDS test"
    assert loaded[1].color == (1, 2, 3)
    assert loaded[1].get_lineweight() == 0.25


def test_stb_roundtrip(tmp_path: Path) -> None:
    table = acadctb.new_stb()
    table.description = "DDS STB"
    path = tmp_path / "test.stb"
    table.save(str(path))
    loaded = acadctb.load(str(path))
    assert loaded.description == "DDS STB"
