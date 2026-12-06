"""DWG text search service and SearchEngine merge tests."""

from __future__ import annotations

from dds_core.application.dwg_text_search_service import DwgTextSearchService
from dds_core.application.search_engine import SearchEngine
from dds_core.domain.models import Document, PageHit, SearchFilters, SearchResult


class FakeDocRepo:
    def __init__(self) -> None:
        self.docs = {
            "d1": Document("d1", "a.pdf", "h", 1, 1, "now", "2026-01-01"),
            "d2": Document("d2", "b.pdf", "h2", 1, 1, "now", "2026-01-02"),
        }

    def get_by_id(self, doc_id):
        return self.docs.get(doc_id)


class FakeDwgRepo:
    def document_ids(self, query):
        return {"d1", "d2"}

    def search(self, query, limit=20):
        return [
            {
                "doc_id": "d1",
                "handle": "2A1",
                "source_type": "TEXT",
                "layout": "Model",
                "clean_text": "насос основной",
                "snippet": "[[DDS_HIGHLIGHT_START]]насос[[DDS_HIGHLIGHT_END]]",
                "rank": -1.0,
            },
            {
                "doc_id": "d2",
                "handle": "2A2",
                "source_type": "MTEXT",
                "layout": "Лист1",
                "clean_text": "насос дополнительный",
                "snippet": "[[DDS_HIGHLIGHT_START]]насос[[DDS_HIGHLIGHT_END]]",
                "rank": -2.0,
            },
        ]


def test_dwg_search_service_groups_and_marks_source() -> None:
    service = DwgTextSearchService(FakeDwgRepo(), FakeDocRepo())
    results = service.search("насос", 10)
    assert len(results) == 2
    assert results[0].doc_id == "d1"
    assert results[0].pages[0].source == "dwg"
    assert results[0].pages[0].layout == "Model"
    assert results[0].pages[0].handle == "2A1"
    assert results[0].pages[0].terms
    assert results[0].last_modified == "2026-01-01"


class FakeBackend:
    def __init__(self):
        self.result = SearchResult(
            doc_id="d1", file_path="a.pdf", pages=[PageHit(0, "pdf")], pages_total=1
        )

    def search_with_count(self, query, filters, limit, offset):
        return [self.result], 1

    def document_ids_for_query(self, query, filters=None):
        return {"d1"}

    def get_capabilities(self):
        return {"basic_search", "count"}


def test_search_engine_merges_dwg_without_cache_mutation() -> None:
    engine = SearchEngine(
        FakeBackend(),
        FakeDocRepo(),
        dwg_search_service=DwgTextSearchService(FakeDwgRepo(), FakeDocRepo()),
    )
    first, total = engine.search_with_count("насос", limit=10)
    second, total2 = engine.search_with_count("насос", limit=10)
    assert total == 2 and total2 == 2
    assert [page.source for page in first[0].pages] == ["pdf", "dwg"]
    assert len(second[0].pages) == 2
    assert any(result.doc_id == "d2" for result in first)


def test_search_engine_skips_dwg_when_filters_are_present() -> None:
    engine = SearchEngine(
        FakeBackend(),
        FakeDocRepo(),
        dwg_search_service=DwgTextSearchService(FakeDwgRepo(), FakeDocRepo()),
    )
    results, total = engine.search_with_count(
        "насос", filters=SearchFilters(object_code="1"), limit=10
    )
    assert total == 1
    assert all(page.source == "pdf" for page in results[0].pages)


def test_search_engine_uses_exact_union_total() -> None:
    class Backend(FakeBackend):
        def document_ids_for_query(self, query, filters=None):
            return {"d1", "pdf-only"}

    engine = SearchEngine(
        Backend(),
        FakeDocRepo(),
        dwg_search_service=DwgTextSearchService(FakeDwgRepo(), FakeDocRepo()),
    )
    _results, total = engine.search_with_count("насос", limit=10)
    assert total == 3



def test_search_engine_skips_dwg_merge_for_doc_id_lazy_page() -> None:
    engine = SearchEngine(
        FakeBackend(),
        FakeDocRepo(),
        dwg_search_service=DwgTextSearchService(FakeDwgRepo(), FakeDocRepo()),
    )
    results, total = engine.search_with_count(
        "насос", filters=SearchFilters(doc_id="d1", page_limit=1), limit=10
    )
    assert total == 1
    assert [result.doc_id for result in results] == ["d1"]
    assert all(page.source == "pdf" for page in results[0].pages)


def test_tag_filters_are_part_of_search_cache_key() -> None:
    class CountingBackend(FakeBackend):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def search_with_count(self, query, filters, limit, offset):
            self.calls += 1
            return super().search_with_count(query, filters, limit, offset)

    backend = CountingBackend()
    engine = SearchEngine(backend, FakeDocRepo())
    engine.search_with_count("насос", filters=SearchFilters(tags_only=True, tag_query="A"))
    engine.search_with_count("насос", filters=SearchFilters())
    assert backend.calls == 2
