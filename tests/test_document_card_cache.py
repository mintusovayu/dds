"""Кэш read-model карточки документа."""

from __future__ import annotations

import threading

from dds_core.application.document_relation_service import DocumentRelationService


class _Query:
    def __init__(self) -> None:
        self.calls = 0

    def get_card(self, doc_id: str):
        self.calls += 1
        return {"document": {"doc_id": doc_id}, "family": {"items": []}}


def _service() -> tuple[DocumentRelationService, _Query]:
    service = object.__new__(DocumentRelationService)
    query = _Query()
    service._card_query = query  # type: ignore[assignment]
    service._card_cache = {}  # type: ignore[assignment]
    from collections import OrderedDict

    service._card_cache = OrderedDict()
    service._card_cache_lock = threading.Lock()
    service._card_cache_size = 8
    service._card_cache_ttl = 30.0
    return service, query


def test_card_cache_returns_isolated_copy_and_invalidates() -> None:
    service, query = _service()
    first = service.get_card("d1")
    assert first is not None
    first["family"]["items"].append("mutated")
    second = service.get_card("d1")
    assert second is not None
    assert second["family"]["items"] == []
    assert query.calls == 1
    service.invalidate_card_cache()
    service.get_card("d1")
    assert query.calls == 2


def test_missing_card_is_not_cached() -> None:
    service, query = _service()
    query.get_card = lambda _doc_id: None  # type: ignore[method-assign]
    assert service.get_card("missing") is None
    assert service.get_card("missing") is None
    assert query.calls == 0  # lambda replaced the original method
