"""Тесты генераторов offline-бенчмарка поиска."""

from __future__ import annotations

import random

from tools.search_quality_eval import (
    _confusable_or_query,
    _confusable_variants,
    _mutations,
)


def test_mutations_cover_original_confusable_separator_typo() -> None:
    """Набор мутаций содержит независимые варианты тега."""
    variants = _mutations("1800-3300-270-PHL-001", random.Random(1))
    kinds = {kind for kind, _ in variants}
    assert "tag_original" in kinds
    assert "tag_confusable" in kinds
    assert "tag_separator" in kinds
    assert "tag_typo" in kinds


def test_confusable_variants_include_cyrillic_form() -> None:
    """Confusable-варианты содержат кириллические замены латиницы."""
    variants = _confusable_variants("3600MCC1012-P3A")
    assert any("Р" in value or "З" in value for value in variants)


def test_confusable_or_query_quotes_variants() -> None:
    """OR-запрос экранирует варианты как phrase-термины."""
    assert _confusable_or_query(["a-b", 'c"d']) == '"a-b" OR "c""d"'
