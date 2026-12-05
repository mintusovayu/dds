"""Domain correlation metrics and source-selection policy."""

from __future__ import annotations

import pytest
from dds_core.application.dwg_text_correlation_service import DwgTextCorrelationService
from dds_core.domain.dwg import DwgTextUnit
from dds_core.domain.dwg_text import (
    choose_text_source,
    correlate_text_units,
    text_tokens,
)
from tests.dwg.helpers import make_artifact


def _unit(text: str, *, layout: str = "Model", source: str = "TEXT") -> DwgTextUnit:
    return DwgTextUnit(
        handle=text,
        source_type=source,
        layer="0",
        raw_text=text,
        clean_text=text,
        space="model" if layout == "Model" else "paper",
        layout=layout,
        block_path=(),
        parent_handle=None,
        bbox=None,
    )


def test_tokens_match_keyboard_layout_and_numbers() -> None:
    assert text_tokens("ЕС-423-1") == text_tokens("EC-423-1")
    assert "1550-xv-0008" in text_tokens("1550-XV-0008")


def test_correlation_high_overlap_and_layout_match() -> None:
    units = (
        _unit("НАСОС 1550-XV-0008", layout="Лист1"),
        _unit("вторая строка", layout="Лист1"),
        _unit("дополнительный текст", layout="Лист1"),
        _unit("НАСОС 1550-XV-0008", layout="Лист1"),
    )
    result = correlate_text_units(
        "a.dwg",
        units,
        ("Насос 1550-XV-0008 вторая строка дополнительный текст",),
    )
    assert result.pdf_tokens == result.intersection
    assert result.recall == 1.0
    assert result.precision == 1.0
    assert result.unique_units == 3
    assert result.total_units == 4
    assert result.layout_pages[0][0] == "Лист1"
    assert result.layout_pages[0][1] == 1
    assert result.decision.source in {"MERGE", "PDF_PRIMARY"}


def test_correlation_pdf_extra_and_dwg_extra() -> None:
    result = correlate_text_units(
        "a.dwg",
        (_unit("насос альфа бета гамма дельта эпсилон дзета эта тета йота"),),
        ("насос альфа бета гамма дельта",),
    )
    assert result.dwg_only > 0
    assert result.pdf_only == 0
    assert result.recall == 1.0
    assert result.precision < 0.6
    assert result.decision.source == "PDF_PRIMARY"


def test_correlation_empty_pdf_and_no_dwg() -> None:
    dwg_only = correlate_text_units("a.dwg", (_unit("насос"),), ())
    assert dwg_only.decision.source == "DWG_PRIMARY"
    assert dwg_only.recall == 0.0
    pdf_only = correlate_text_units("a.dwg", (), ("pdf text",))
    assert pdf_only.decision.source == "PDF_ONLY"
    assert pdf_only.precision == 0.0


@pytest.mark.parametrize(
    "kwargs,expected",
    [
        ({"pdf_tokens": 100, "dwg_tokens": 100, "unit_count": 10, "recall": 0.8, "precision": 0.8}, "MERGE"),
        ({"pdf_tokens": 100, "dwg_tokens": 50, "unit_count": 10, "recall": 0.8, "precision": 0.4}, "PDF_PRIMARY"),
        ({"pdf_tokens": 3, "dwg_tokens": 50, "unit_count": 10, "recall": 0.2, "precision": 0.2}, "PDF_OCR_CANDIDATE"),
        ({"pdf_tokens": 100, "dwg_tokens": 50, "unit_count": 10, "recall": 0.2, "precision": 0.2}, "MANUAL_REVIEW"),
    ],
)
def test_decision_policy(kwargs, expected) -> None:
    assert choose_text_source(**kwargs).source == expected


def test_correlation_service_uses_injected_pdf_source() -> None:
    class Source:
        def page_texts(self, path: str) -> tuple[str, ...]:
            assert path == "a.pdf"
            return ("насос",)

    artifact = make_artifact()
    service = DwgTextCorrelationService(Source())
    result = service.correlate(artifact, "a.pdf")
    assert result.pdf_pages == 1
    assert result.pdf_tokens > 0


def test_correlation_stored_source() -> None:
    class Source:
        def page_texts(self, path: str) -> tuple[str, ...]:
            return ("",)

    class Stored:
        def page_texts_for_doc(self, doc_id: str) -> tuple[str, ...]:
            assert doc_id == "doc-1"
            return ("насос",)

    artifact = make_artifact()
    result = DwgTextCorrelationService(Source()).correlate_stored(artifact, "doc-1", Stored())
    assert result.pdf_pages == 1
    assert result.pdf_tokens > 0


def test_pymupdf_pdf_source_reads_real_pair() -> None:
    from pathlib import Path

    import pytest
    from dds_core.infrastructure.pymupdf_pdf_text_source import PyMuPDFPdfTextSource

    pdf = Path(__file__).resolve().parents[1] / ".dwg-samples/pdf/1800-0000-220-LST-002-0.pdf"
    if not pdf.is_file():
        pytest.skip("sample PDF is not available")
    pages = PyMuPDFPdfTextSource().page_texts(str(pdf))
    assert pages
    assert any("насос" in page.lower() or "mekhanobr" in page.lower() for page in pages)
