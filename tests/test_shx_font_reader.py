"""SHX collection and parser smoke tests."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.shx_font_reader import ShxFontReader

FONTS = Path("assets/fonts/shx")


def test_collection_is_present() -> None:
    names = ShxFontReader(FONTS).available()
    assert "iso3098.shx" in names
    assert "kst32b.shx" in names


def test_iso3098_parses_to_path() -> None:
    payload = ShxFontReader(FONTS).text_path("iso3098.shx", "ABC", 10.0)
    assert payload["font"] == "iso3098.shx"
    assert len(payload["points"]) >= 4


def test_shx_reader_rejects_path_traversal(tmp_path: Path) -> None:
    import pytest
    from dds_core.infrastructure.shx_font_reader import ShxFontReader

    reader = ShxFontReader(tmp_path)
    with pytest.raises(ValueError, match="invalid SHX font name"):
        reader.load("../escape.shx")
    with pytest.raises(ValueError, match="invalid SHX font name"):
        reader.load("subdir/font.shx")
