"""Phase D data/performance guardrails."""

from __future__ import annotations

from dds_core.application.metadata_filter_query_builder import MetadataFilterQueryBuilder
from dds_core.domain.models import SearchFilters
from dds_core.infrastructure.database import DatabaseManager


def test_tags_only_filter_uses_tag_evidence_prefix() -> None:
    conditions, params = MetadataFilterQueryBuilder().build(
        SearchFilters(tags_only=True, tag_query="EC-423")
    )
    sql = " ".join(conditions)
    assert "tag_evidence" in sql
    assert "page_text" not in sql
    assert params == ("EC-423%",)


def test_index_status_checks_fts_parity_counts(tmp_path) -> None:
    calls: list[str] = []

    class _Db:
        def execute(self, query: str, params: tuple = ()):
            calls.append(query)
            if "COUNT(*) FROM documents" in query:
                return [(1,)]
            if "COUNT(*) FROM page_text" in query:
                return [(1,)]
            if "COUNT(*) FROM text_index_fts" in query:
                return [(1,)]
            if "COUNT(*) FROM document_search_fts" in query:
                return [(1,)]
            raise AssertionError(query)

    manager = DatabaseManager.__new__(DatabaseManager)
    manager._db = _Db()  # type: ignore[assignment]
    status = manager.index_status()
    assert status.requires_reindex is False
    assert status.page_fts_pages == 1
    assert status.fts_documents == 1
    assert any("COUNT(*) FROM text_index_fts" in query for query in calls)
    assert any("COUNT(*) FROM document_search_fts" in query for query in calls)

def test_tag_extraction_uses_streaming_iter_rows() -> None:
    from dds_core.infrastructure.sqlite_tag_repository import SqliteTagRepository

    used: list[str] = []

    class _Db:
        def execute(self, query, params=()):
            raise AssertionError("full fetch must not be used")

        def iter_rows(self, query, params=(), batch_size=1000):
            used.append(query)
            yield ("d1", 1, "1550-XV-001 pump")

    repo = object.__new__(SqliteTagRepository)
    repo._db = _Db()  # type: ignore[assignment]
    docs = {"d1": {"doc_id": "d1", "title": "Doc", "path": "d.pdf"}}
    entities: dict = {}
    evidence: list = []
    repo._extract_all_tags(docs, entities, evidence, doc_ids={"d1"})
    assert used
    assert evidence
