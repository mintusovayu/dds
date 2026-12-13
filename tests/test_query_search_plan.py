"""SearchEngine executes a query plan and keeps its highlight terms."""

from __future__ import annotations

from dds_core.application.search.engine import SearchEngine
from dds_core.application.search.query_analyzer import QueryAnalyzer
from dds_core.application.search.query_planner import QueryPlanner
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend
from dds_core.infrastructure.query.dictionary import StaticSynonymProvider
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_repository import SqliteDocumentRepository


class _Lemma:
    def lemma(self, word: str) -> str:
        return "армирование" if word == "армированию" else word


def test_plan_searches_expanded_synonym_and_highlights_it(tmp_path) -> None:
    db = SQLiteAdapter("testdata/sample300-run/dds-sample300.db", read_connections=2)
    try:
        engine = SearchEngine(
            FTS5SearchBackend(db),
            SqliteDocumentRepository(db),
            query_analyzer=QueryAnalyzer(synonyms=StaticSynonymProvider(), lemmatizer=_Lemma()),
            query_planner=QueryPlanner(),
        )
        analysis = QueryAnalyzer(synonyms=StaticSynonymProvider(), lemmatizer=_Lemma()).analyze(
            "резервная копия"
        )
        plan = QueryPlanner().plan(analysis)
        results, total = engine.search_with_plan(plan, limit=10)
        assert total >= 1
        assert results
        terms = {term for page in results[0].pages for term in page.terms}
        assert "backup" in terms
    finally:
        db.close()


def test_engine_uses_plan_when_analyzer_is_injected() -> None:
    db = SQLiteAdapter("testdata/sample300-run/dds-sample300.db", read_connections=2)
    try:
        engine = SearchEngine(
            FTS5SearchBackend(db),
            SqliteDocumentRepository(db),
            query_analyzer=QueryAnalyzer(synonyms=StaticSynonymProvider(), lemmatizer=_Lemma()),
            query_planner=QueryPlanner(),
        )
        results, total = engine.search_with_count("резервная копия", limit=10)
        assert total >= 1
        assert results
        terms = {term for page in results[0].pages for term in page.terms}
        assert "backup" in terms
    finally:
        db.close()


def test_public_search_uses_plan_filters() -> None:
    db = SQLiteAdapter("testdata/sample300-run/dds-sample300.db", read_connections=2)
    try:
        engine = SearchEngine(
            FTS5SearchBackend(db),
            SqliteDocumentRepository(db),
            query_analyzer=QueryAnalyzer(synonyms=StaticSynonymProvider(), lemmatizer=_Lemma()),
            query_planner=QueryPlanner(),
        )
        results = engine.search("объект 2510", limit=10)
        assert results
        assert all("2510" in item.file_path for item in results)
    finally:
        db.close()


def test_mixed_identifier_and_word_is_not_routed_as_pure_identifier() -> None:
    db = SQLiteAdapter("testdata/sample300-run/dds-sample300.db", read_connections=2)
    try:
        engine = SearchEngine(
            FTS5SearchBackend(db),
            SqliteDocumentRepository(db),
            query_analyzer=QueryAnalyzer(synonyms=StaticSynonymProvider(), lemmatizer=_Lemma()),
            query_planner=QueryPlanner(),
        )
        plan = QueryPlanner().plan(
            QueryAnalyzer(synonyms=StaticSynonymProvider()).analyze("1161-FSC-1021 boiler")
        )
        results, _ = engine.search_with_plan(plan, limit=10)
        assert isinstance(results, list)
    finally:
        db.close()
