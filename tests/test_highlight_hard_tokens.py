"""Подсветка «сложных» токенов, встречающихся в реальной РД.

В выборке БД массово присутствуют конструкции с пунктуацией,
длинными обозначениями, префиксами и смешанной кириллицей/латиницей.
Эти тесты фиксируют поведение поиска и подсветки для таких классов.
"""

from __future__ import annotations

import pymupdf
import pytest
from dds_core.application.highlights_service import HighlightsService
from dds_core.domain.models import WordEntry, WordIndex
from dds_core.domain.text_normalization import normalize_text
from dds_core.infrastructure.pymupdf_text_extractor import (
    PyMuPDFTextExtractor,
    _word_alias_parts,
)

_TOKENS = (
    "A/B",
    '"fire"',
    "cable-channel",
    "equipment.",
    "1800-2330-265-DTL-026",
    "3x70",
    "0,4",
    "1:500",
    "A-A",
    "(1800-2100-210-DTL-014)",
    "TP_014",
    "1800-2100-210-DTL-001",
)


def _token_index(tmp_path) -> WordIndex:
    path = tmp_path / "hard-tokens.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=420)
    for i, token in enumerate(_TOKENS):
        page.insert_text((40, 40 + i * 25), token, fontsize=10)
    doc.save(str(path))
    doc.close()
    extractor = PyMuPDFTextExtractor()
    document = extractor.open_document(str(path))
    try:
        return document.build_word_index(0)
    finally:
        document.close()


@pytest.mark.parametrize(
    "term",
    [
        "A/B",
        "B",
        "fire",
        "cable",
        "channel",
        "equipment",
        "1800-2330-265-DTL-026",
        "3x70",
        "0,4",
        "1:500",
        "A-A",
        "(1800-2100-210-DTL-014)",
        "TP_014",
        "1800-2100-210-DTL-001",
        "1800-2100-210-DTL-014",
    ],
)
def test_hard_token_is_highlighted(tmp_path, term: str) -> None:
    index = _token_index(tmp_path)
    highlights, _, _ = HighlightsService().search_highlights(index, [term])
    assert highlights, f"нет подсветки для {term!r}"


def test_long_code_prefix_fallback(tmp_path) -> None:
    index = _token_index(tmp_path)
    highlights, _, _ = HighlightsService().search_highlights(index, ["1800-2330-265"])
    assert highlights


def test_cable_prefix_fallback(tmp_path) -> None:
    index = _token_index(tmp_path)
    highlights, _, _ = HighlightsService().search_highlights(index, ["cabl"])
    assert highlights


def test_mixed_cyrillic_latin_normalization() -> None:
    original = "ЕС-423-1"
    normalized = normalize_text(original)
    entry = WordEntry(
        x0=10,
        y0=10,
        x1=100,
        y1=20,
        original=original,
        normalized=normalized,
        block_no=0,
        line_no=0,
        word_no=0,
    )
    index = WordIndex(
        by_normalized={normalized: [entry]},
        by_line={(0, 0): [entry]},
        page_width=200,
        page_height=100,
        rotation=0,
    )
    highlights, _, _ = HighlightsService().search_highlights(index, ["EC-423-1"])
    assert len(highlights) == 1
    assert highlights[0].term == "EC-423-1"


def test_numero_and_underscore_aliases() -> None:
    entries = [
        WordEntry(
            x0=10,
            y0=10 + i * 20,
            x1=100,
            y1=20 + i * 20,
            original=original,
            normalized=normalize_text(original),
            block_no=0,
            line_no=i,
            word_no=0,
        )
        for i, original in enumerate(("№1", "TP_014", "№23)."))
    ]
    by_normalized: dict[str, list[WordEntry]] = {}
    for entry in entries:
        by_normalized.setdefault(entry.normalized, []).append(entry)
    index = WordIndex(
        by_normalized=by_normalized,
        by_line={},
        page_width=200,
        page_height=100,
        rotation=0,
    )
    service = HighlightsService()
    assert "1" in _word_alias_parts("№1")
    assert service.search_highlights(index, ["TP_014"])[0]
    assert service.search_highlights(index, ["TP"])[0]
