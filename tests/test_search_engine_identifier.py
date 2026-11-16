"""Интеграция identifier-поиска в SearchEngine."""

from __future__ import annotations

from typing import Any

from dds_core.application.search_engine import SearchEngine
from dds_core.domain.models import (
    Document,
    IdentifierHit,
    SearchFilters,
)


class _Backend:
    def __init__(self) -> None:
        self.calls = 0

    def search(self, **kwargs: Any) -> list:
        self.calls += 1
        return []

    def search_with_count(self, **kwargs: Any) -> tuple[list, int]:
        self.calls += 1
        return [], 0

    def get_capabilities(self) -> set[str]:
        return set()


class _Documents:
    def get_by_id(self, doc_id: str) -> Document | None:
        return Document(
            doc_id=doc_id,
            file_path="dir/doc.pdf",
            file_hash="hash",
            page_count=1,
        )

    def get_page_text(self, doc_id: str, page_number: int) -> str:
        return "Original TAG-1 text"


class _Identifiers:
    def __init__(self) -> None:
        self.calls = 0

    def search(self, query: str, limit: int = 50) -> list[IdentifierHit]:
        self.calls += 1
        return [
            IdentifierHit(
                doc_id="doc-1",
                page_number=0,
                original="TAG-1",
                skeleton="tag-1",
                score=1.0,
            )
        ]

    def count(self) -> int:
        return 1


def test_identifier_query_uses_identifier_index() -> None:
    backend = _Backend()
    identifiers = _Identifiers()
    engine = SearchEngine(backend, _Documents(), identifiers)  # type: ignore[arg-type]

    results, total = engine.search_with_count(
        "TAG-1", filters=SearchFilters(), limit=10, offset=0
    )

    assert total == 1
    assert results[0].doc_id == "doc-1"
    assert "Original" in results[0].pages[0].snippet
    assert results[0].pages[0].terms == ("TAG-1",)
    assert identifiers.calls == 1
    assert backend.calls == 0


def test_natural_query_falls_back_to_fts() -> None:
    backend = _Backend()
    identifiers = _Identifiers()
    engine = SearchEngine(backend, _Documents(), identifiers)  # type: ignore[arg-type]

    results, total = engine.search_with_count(
        "насос", filters=SearchFilters(), limit=10, offset=0
    )

    assert results == []
    assert total == 0
    assert identifiers.calls == 0
    assert backend.calls == 1


def test_identifier_with_filter_falls_back_to_fts() -> None:
    backend = _Backend()
    identifiers = _Identifiers()
    engine = SearchEngine(backend, _Documents(), identifiers)  # type: ignore[arg-type]

    engine.search_with_count(
        "TAG-1",
        filters=SearchFilters(object_code="3600"),
        limit=10,
        offset=0,
    )

    assert identifiers.calls == 0
    assert backend.calls == 1


def test_pure_letter_tag_uses_confusable_fts() -> None:
    backend = _Backend()
    identifiers = _Identifiers()
    engine = SearchEngine(backend, _Documents(), identifiers)  # type: ignore[arg-type]

    engine.search_with_count("РЗА", filters=SearchFilters(), limit=10, offset=0)

    assert identifiers.calls == 0
    assert backend.calls == 1
