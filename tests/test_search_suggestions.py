"""Stage 2: search suggestion service, repository and API."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from dds_core.application.search_suggestion_service import SearchSuggestionService
from dds_core.domain.search import SearchSuggestion
from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION, DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_query_popularity_repository import (
    SqliteQueryPopularityRepository,
)
from dds_core.infrastructure.sqlite_search_suggestion_repository import (
    SqliteSearchSuggestionRepository,
)
from dds_core.infrastructure.sqlite_suggestion_term_repository import (
    SqliteSuggestionTermRepository,
)
from dds_web.api import router as api_router
from dds_web.context import get_search_deps
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _FakeRepository:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str | None, str | None, str | None, int]] = []

    def suggest_documents(
        self,
        prefix,
        *,
        object_code=None,
        discipline_code=None,
        document_type_code=None,
        limit=10,
    ):
        self.calls.append(
            (prefix, object_code, discipline_code, document_type_code, limit)
        )
        return [
            SearchSuggestion("1", "Hydraulic calculation", "hydraulic.pdf"),
            SearchSuggestion("2", "Hydraulic report", "report.pdf"),
            SearchSuggestion("1", "Hydraulic calculation", "hydraulic.pdf"),
            SearchSuggestion("3", "Other document", "other.pdf"),
        ]


def test_suggestion_service_ranks_and_caches() -> None:
    repo = _FakeRepository()
    service = SearchSuggestionService(repo, cache_size=4, cache_ttl_seconds=60)
    first = service.suggest("Hydraulic", limit=2)
    assert [item.doc_id for item in first] == ["2", "1"]
    assert len(repo.calls) == 1
    second = service.suggest("Hydraulic", limit=2)
    assert second == first
    assert len(repo.calls) == 1
    assert service.suggest("H", limit=2) == []
    assert repo.calls[0][1:] == (None, None, None, 4)


def _create_db(tmp_path) -> SQLiteAdapter:
    adapter = SQLiteAdapter(str(tmp_path / "suggest.db"))
    DatabaseManager(adapter).ensure_all()
    return adapter


def _insert_doc(
    adapter: SQLiteAdapter,
    doc_id: str,
    file_path: str,
    title: str,
    *,
    object_code: str = "2840",
) -> None:
    adapter.execute_write(
        "INSERT INTO documents "
        "(doc_id, file_path, file_hash, file_size, page_count, indexed_at, "
        "last_modified, doc_title, object_code) "
        "VALUES (?, ?, ?, 0, 0, '', '', ?, ?)",
        (doc_id, file_path, doc_id, title, object_code),
    )


def test_term_dictionary_rebuild_and_lookup(tmp_path) -> None:
    adapter = _create_db(tmp_path)
    try:
        _insert_doc(adapter, "d1", r"TDM\d1.pdf", "Hydraulic calculation")
        _insert_doc(adapter, "d2", r"TDM\d2.pdf", "Hydraulic report")
        _insert_doc(adapter, "d3", r"TDM\d3.pdf", "Hydraulic pump")
        repo = SqliteSuggestionTermRepository(adapter)
        count = repo.rebuild_terms()
        assert count >= 1
        terms = repo.suggest_terms("hyd", limit=5)
        assert terms
        assert all(item.kind == "term" for item in terms)
        assert terms[0].text == "hydraulic"
        assert "and" not in {item.text for item in terms}
        assert "123" not in {item.text for item in terms}
    finally:
        adapter.close()


def test_sqlite_suggestion_repository_and_index_plan(tmp_path) -> None:
    adapter = _create_db(tmp_path)
    try:
        _insert_doc(adapter, "d1", r"TDM\1800-HYDRAULIC-001.pdf", "Hydraulic calculation")
        _insert_doc(adapter, "d2", r"TDM\1800-OTHER.pdf", "Other report", object_code="9999")
        _insert_doc(adapter, "d3", r"TDM\HYDRAULIC-002.pdf", "")
        repo = SqliteSearchSuggestionRepository(adapter)
        items = repo.suggest_documents(
            "Hydraulic", object_code="2840", limit=5
        )
        assert {item.doc_id for item in items} == {"d1", "d3"}
        assert items[0].text == "Hydraulic calculation"
        assert items[0].hint.endswith(".pdf")

        indexes = {
            str(row[0])
            for row in adapter.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
        assert "idx_documents_title_nocase" in indexes
        assert "idx_documents_basename_nocase" in indexes
    finally:
        adapter.close()


def test_suggestions_api_contract() -> None:
    class _Service:
        def suggest(self, prefix, **kwargs):
            return [SearchSuggestion("d1", "Hydraulic calculation", "h.pdf", 0.9)]

    deps = SimpleNamespace(
        search_engine=None,
        search_suggestion_service=_Service(),
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=None,
        native_file_repository=None,
        event_bus=SimpleNamespace(publish=lambda _event: None),
        enrichment_cache=None,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_search_deps] = lambda: deps
    try:
        with TestClient(app) as client:
            response = client.get("/api/search/suggest", params={"q": "Hyd"})
            assert response.status_code == 200
            body = response.json()
            assert body["query"] == "Hyd"
            assert body["items"][0]["id"] == "doc:d1"
            assert body["items"][0]["kind"] == "document"
            assert body["items"][0]["hint"] == "h.pdf"
            bad = client.get("/api/search/suggest", params={"q": "x", "limit": 99})
            assert bad.status_code == 422
    finally:
        deps.api_executor.shutdown(wait=True)


def test_v21_adds_suggestion_indexes(tmp_path) -> None:
    adapter = _create_db(tmp_path)
    try:
        adapter.execute_write("DROP INDEX idx_documents_title_nocase")
        adapter.execute_write("DROP INDEX idx_documents_basename_nocase")
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (20, datetime('now'), 'test v20')"
        )
        DatabaseManager(adapter).migrate()
        indexes = {
            str(row[0])
            for row in adapter.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
        assert "idx_documents_title_nocase" in indexes
        assert "idx_documents_basename_nocase" in indexes
        assert adapter.execute(
            "SELECT MAX(version) FROM schema_version"
        )[0][0] == CURRENT_SCHEMA_VERSION
        tables = {
            str(row[0])
            for row in adapter.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert "suggestion_term" in tables
        assert "suggestion_term_context" in tables
        assert "query_popularity" in tables
        assert "suggestion_term_staging" in tables
        assert "suggestion_term_context_staging" in tables
        assert "tag_entity" in tables
        assert "tag_evidence" in tables
        assert "tag_relation" in tables
        assert "tag_doc_state" in tables
    finally:
        adapter.close()


def test_suggestions_api_supports_term_kind() -> None:
    class _Service:
        def suggest(self, prefix, **kwargs):
            return [SearchSuggestion("term:hydraulic", "hydraulic", "термин", 1.0, "term")]

    deps = SimpleNamespace(
        search_engine=None,
        search_suggestion_service=_Service(),
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=None,
        native_file_repository=None,
        event_bus=SimpleNamespace(publish=lambda _event: None),
        enrichment_cache=None,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_search_deps] = lambda: deps
    try:
        with TestClient(app) as client:
            response = client.get("/api/search/suggest", params={"q": "hyd"})
            assert response.status_code == 200
            assert response.json()["items"][0]["kind"] == "term"
            assert response.json()["items"][0]["text"] == "hydraulic"
    finally:
        deps.api_executor.shutdown(wait=True)


def test_service_merges_and_rebuilds_terms() -> None:
    class _Terms:
        def __init__(self) -> None:
            self.rebuilt = 0

        def suggest_terms(self, prefix, limit=8, **kwargs):
            return [SearchSuggestion("term:hydraulic", "hydraulic", "термин", 5.0, "term")]

        def rebuild_terms(self):
            self.rebuilt += 1
            return 1

    repo = _FakeRepository()
    terms = _Terms()
    service = SearchSuggestionService(repo, term_repository=terms)
    items = service.suggest("Hyd", limit=8)
    assert any(item.kind == "term" for item in items)
    service.suggest("Hyd", limit=8)
    assert service.rebuild_terms() == 1
    assert terms.rebuilt == 1


def test_popularity_aggregate(tmp_path) -> None:
    adapter = _create_db(tmp_path)
    try:
        repo = SqliteQueryPopularityRepository(adapter)
        repo.record_query("Hydraulic calculation")
        repo.record_query("hydraulic calculation")
        repo.record_query("Hydraulic report")
        items = repo.suggest_popular("hyd", limit=5)
        assert items[0].text == "hydraulic calculation"
        assert items[0].score == 2.0
        assert items[0].kind == "popular"
    finally:
        adapter.close()


def test_context_terms_are_filtered(tmp_path) -> None:
    adapter = _create_db(tmp_path)
    try:
        _insert_doc(adapter, "d1", r"TDM\hydro.pdf", "Hydraulic calculation", object_code="2840")
        _insert_doc(adapter, "d2", r"TDM\other.pdf", "Hydraulic report", object_code="9999")
        repo = SqliteSuggestionTermRepository(adapter)
        repo.rebuild_terms()
        scoped = repo.suggest_terms("hyd", object_code="2840")
        assert "hydraulic" in {item.text for item in scoped}
        other = repo.suggest_terms("hyd", object_code="9999")
        assert "hydraulic" in {item.text for item in other}
        assert all(item.kind == "term" for item in scoped + other)
    finally:
        adapter.close()


def test_service_popularity_profile_and_stats() -> None:
    class _Popularity:
        def record_query(self, query):
            self.recorded = query

        def suggest_popular(self, prefix, limit=8):
            return [SearchSuggestion("popular:p", "popular query", "популярный", 10.0, "popular")]

    class _Terms:
        def suggest_terms(self, prefix, limit=8, **kwargs):
            return [SearchSuggestion("term:t", "term", "термин", 1.0, "term")]

        def rebuild_terms(self):
            return 1

    popularity = _Popularity()
    service = SearchSuggestionService(
        _FakeRepository(),
        term_repository=_Terms(),
        popularity_repository=popularity,
    )
    items = service.suggest("Hyd", limit=8, profile="popular")
    assert any(item.kind == "popular" for item in items)
    service.record_query("Hyd")
    assert popularity.recorded == "Hyd"
    stats = service.stats()
    assert stats["requests"] >= 1
    assert stats["popular"] >= 1


def test_suggestions_stats_and_profile_api() -> None:
    class _Service:
        def suggest(self, prefix, **kwargs):
            assert kwargs["profile"] == "terms"
            return []

        def stats(self):
            return {"requests": 7, "cache_hits": 3}

    deps = SimpleNamespace(
        search_engine=None,
        search_suggestion_service=_Service(),
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=None,
        native_file_repository=None,
        event_bus=SimpleNamespace(publish=lambda _event: None),
        enrichment_cache=None,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_search_deps] = lambda: deps
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/search/suggest", params={"q": "hyd", "profile": "terms"}
            )
            assert response.status_code == 200
            stats = client.get("/api/search/suggest/stats")
            assert stats.status_code == 200
            assert stats.json()["requests"] == 7
            bad = client.get(
                "/api/search/suggest", params={"q": "hyd", "profile": "unknown"}
            )
            assert bad.status_code == 422
    finally:
        deps.api_executor.shutdown(wait=True)


def test_wbs_backfill_codes_are_present_in_default_references() -> None:
    import json
    from pathlib import Path

    from dds_core.infrastructure.wbs_backfill import WBS_BACKFILL

    data = json.loads(
        (Path(__file__).resolve().parents[1] / "docs" / "default_references.json")
        .read_text(encoding="utf-8")
    )
    assert len(WBS_BACKFILL) == 17
    assert set(WBS_BACKFILL) <= set(data["objects"]["codes"])


def test_v25_backfills_curated_wbs_codes(tmp_path) -> None:
    adapter = _create_db(tmp_path)
    try:
        adapter.execute_write("DELETE FROM object_reference")
        adapter.execute_write("DELETE FROM object_reference_alias")
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (24, datetime('now'), 'test v24')"
        )
        DatabaseManager(adapter).migrate()
        codes = {
            str(row[0])
            for row in adapter.execute("SELECT code FROM object_reference")
        }
        assert {"0000", "2810", "8215", "8225"} <= codes
        aliases = {
            str(row[0])
            for row in adapter.execute(
                "SELECT alias FROM object_reference_alias WHERE code = '2810'"
            )
        }
        assert "Radio coverage" in aliases
    finally:
        adapter.close()


def test_russian_forms_are_lemmatized_and_deduplicated(tmp_path) -> None:
    from dds_core.infrastructure.term_normalizer import TermNormalizer

    normalizer = TermNormalizer()
    assert normalizer.normalize("схемы") == "схема"
    assert normalizer.normalize("оборудования") == "оборудование"
    assert normalizer.normalize("данные") == "данные"

    adapter = _create_db(tmp_path)
    try:
        _insert_doc(adapter, "d1", r"TDM\\a.pdf", "Схемы оборудования")
        _insert_doc(adapter, "d2", r"TDM\\b.pdf", "Схема оборудования")
        _insert_doc(adapter, "d3", r"TDM\\c.pdf", "Схем оборудования")
        repo = SqliteSuggestionTermRepository(adapter)
        repo.rebuild_terms()
        terms = {item.text for item in repo.suggest_terms("схемы", limit=20)}
        assert "схема" in terms
        assert "схемы" not in terms
        equipment = {item.text for item in repo.suggest_terms("оборудования", limit=20)}
        assert "оборудование" in equipment
    finally:
        adapter.close()


def test_tag_suggestions_are_a_separate_group() -> None:
    class _TagRepo:
        def suggest_tags(self, prefix, limit=8):
            return [
                SearchSuggestion(
                    doc_id="tag:1550-XV-0008",
                    text="1550-XV-0008",
                    hint="Butterfly valve",
                    score=1.0,
                    kind="tag",
                )
            ]

    service = SearchSuggestionService(
        _FakeRepository(), tag_repository=_TagRepo(), cache_size=4
    )
    items = service.suggest("1550", limit=4)
    tags = [item for item in items if item.kind == "tag"]
    assert tags
    assert tags[0].text == "1550-XV-0008"
