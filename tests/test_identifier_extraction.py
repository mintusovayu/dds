"""Тесты извлечения идентификаторов и skeleton-канонизации."""

from __future__ import annotations

from dds_core.application.identifier_extraction import (
    confusable_query_variants,
    extract_identifiers,
    is_identifier_query,
    is_letter_tag_query,
    skeletonize,
)


def test_confusable_tag_forms_share_skeleton() -> None:
    """Кириллица/латиница/цифра дают одинаковый skeleton."""
    variants = (
        "3600MCC1012-РЗА",
        "3600MCC1012-P3A",
        "3600MCC1012-Р3А",
    )
    assert {skeletonize(value) for value in variants} == {"3600mcc1012-p3a"}


def test_extract_identifiers_keeps_offsets_and_skips_words() -> None:
    """Извлекается тег, обычное слово игнорируется."""
    text = "См. 3600MCC1012-РЗА, далее обычное слово"
    candidates = extract_identifiers(text)
    assert [item.original for item in candidates] == ["3600MCC1012-РЗА"]
    candidate = candidates[0]
    assert text[candidate.start : candidate.end] == candidate.original


def test_identifier_query_detection() -> None:
    assert is_identifier_query("3600MCC1012-РЗА")
    assert is_identifier_query("TQR-163-C")
    assert not is_identifier_query("корпус крупного дробления")


def test_pure_letter_tag_query_and_variants() -> None:
    assert is_letter_tag_query("РЗА")
    assert not is_letter_tag_query("P3A")
    variants = confusable_query_variants("РЗА")
    assert "РЗА" in variants
    assert any("p" in value.lower() for value in variants)
