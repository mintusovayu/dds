"""Извлечение ссылок из TQR-текста."""

from dds_core.application.tqr_reference_extractor import TqrReferenceExtractor


def test_references_block_multiple_codes() -> None:
    text = (
        "References (List all drawings)\n"
        "1800-1410-214-DTL-001-3、1800-1410-214-DTL-002-0\n"
        "A9PKS300-0000-225-EDC-001-1\n"
        "Impact on other WBS objects\n"
        "1800-9999-214-DTL-999-0"
    )
    codes = TqrReferenceExtractor().extract(text)
    assert "1800-1410-214-DTL-001-3" in codes
    assert "1800-1410-214-DTL-002-0" in codes
    assert "A9PKS300-0000-225-EDC-001-1" in codes
    assert "1800-9999-214-DTL-999-0" not in codes


def test_fallback_without_heading_and_deduplication() -> None:
    text = "1800-1410-214-DTL-001-0\n1800-1410-214-DTL-001-0"
    assert TqrReferenceExtractor().extract(text) == ["1800-1410-214-DTL-001-0"]
