"""Проверки компактного дерева комплекта документов."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / "dds_web" / "static" / "css" / "base.css").read_text(encoding="utf-8")
JS = (ROOT / "dds_web" / "static" / "js" / "document_card.js").read_text(encoding="utf-8")


def test_file_actions_gap_reduced() -> None:
    assert "gap: var(--space-0-5);" in CSS
    assert "margin-right: 3px;" in CSS


def test_set_row_gap_and_full_name() -> None:
    assert ".doc-set-panel .doc-card__set-row { gap: var(--space-0-5); }" in CSS
    assert "is-measuring-name" in CSS
    assert "text-overflow: clip;" in CSS


def test_revision_badges_are_fitted_to_name() -> None:
    assert "_fitSetRevisionBadges" in JS
    assert "scrollWidth" in JS
    assert 'style.display = "none"' in JS


def test_relation_document_lists_have_no_bullets() -> None:
    assert ".doc-card__list {" in CSS
    assert "list-style: none;" in CSS
    assert ".doc-card__list li::marker" in CSS
