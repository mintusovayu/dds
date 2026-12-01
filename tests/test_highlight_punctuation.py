"""Подсветка токенов, которые FTS5 отделяет пунктуацией."""

from __future__ import annotations

import fitz
from dds_core.application.highlights_service import HighlightsService
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor


def test_punctuation_tokens_are_highlighted(tmp_path) -> None:
    path = tmp_path / "punctuation.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), 'A/box "fire" cable-channel equipment. cables cabling')
    doc.save(str(path))
    doc.close()

    extractor = PyMuPDFTextExtractor()
    document = extractor.open_document(str(path))
    try:
        index = document.build_word_index(0)
    finally:
        document.close()

    service = HighlightsService()
    for term in ("box", "fire", "cable", "channel", "equipment", "cabl"):
        highlights, _, _ = service.search_highlights(index, [term])
        assert highlights, f"нет подсветки для {term!r}"
