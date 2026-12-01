"""Проверки полноэкранного просмотра документа."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "dds_web" / "static" / "css" / "base.css").read_text(encoding="utf-8")
APP = (ROOT / "dds_web" / "static" / "js" / "app.js").read_text(encoding="utf-8")


def test_fullscreen_buttons_are_overlay_icons() -> None:
    assert ".doc-page-controls {" in CSS
    assert ".doc-page-btn {" in CSS
    assert ".tab-panel.is-fullscreen .doc-page-fullscreen-btn" in CSS
    assert 'class="doc-page-btn doc-fullscreen-card"' in APP
    assert 'class="doc-page-btn doc-fullscreen-exit"' in APP


def test_fullscreen_hides_chrome_and_narrows_tree() -> None:
    assert ".tab-panel.is-fullscreen .doc-header {" in CSS
    assert "display: none;" in CSS
    assert ".tab-panel.is-fullscreen .doc-nav-controls {" in CSS
    assert "grid-template-columns: minmax(0, 1fr) 210px;" in CSS
    assert ".tab-panel.is-fullscreen .doc-card__set-rev-list" in CSS
    assert ".tab-panel.is-fullscreen .doc-card__set .file-actions" in CSS


def test_fullscreen_keeps_initial_last_and_pinned_tabs() -> None:
    assert "fullscreenSession" in APP
    assert "_closeTransientFullscreenTab" in APP
    assert "_trackFullscreenTab" in APP
    assert "session.pinned" in APP
    assert "session.temporary" in APP
