"""Проверки клавиатурной навигации UI."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTOCOMPLETE = (ROOT / "dds_web" / "static" / "js" / "autocomplete.js").read_text(encoding="utf-8")
COORDINATOR = (ROOT / "dds_web" / "static" / "js" / "filter_coordinator.js").read_text(
    encoding="utf-8"
)
APP = (ROOT / "dds_web" / "static" / "js" / "app.js").read_text(encoding="utf-8")


def test_autocomplete_arrows_leave_field_without_dropdown() -> None:
    assert "this._onArrowDown" in AUTOCOMPLETE
    assert "this._onArrowUp" in AUTOCOMPLETE
    assert "if (!dropdownVisible)" in AUTOCOMPLETE


def test_filter_arrow_cycle_and_search_bridge() -> None:
    assert "onArrowDown:" in COORDINATOR
    assert "onArrowUp:" in COORDINATOR
    assert "_bindSearchNavigation" in COORDINATOR
    assert "INPUT_IDS.object" in COORDINATOR
    assert 'prevId: "search-input"' in COORDINATOR
    assert "NAME_INPUT_ID" in COORDINATOR
    assert "filter-file-name" in COORDINATOR
    assert "ArrowDown" in COORDINATOR


def test_escape_leaves_fullscreen() -> None:
    assert 'e.key !== "Escape"' in APP
    assert "TabManager.exitFullscreen()" in APP
