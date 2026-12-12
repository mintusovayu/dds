"""Query-plan regression checks for FTS and secondary-phase reads."""

from __future__ import annotations

from pathlib import Path

from dds_core.domain.index_plan import DocumentIndexPlan, PageRecord
from dds_core.domain.models import SearchFilters
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter


class _CapturingDb:
    def __init__(self, inner: SQLiteAdapter) -> None:
        self.inner = inner
        self.queries: list[str] = []

    def execute(self, query: str, params: tuple = ()):
        self.queries.append(query)
        return self.inner.execute(query, params)

    def __getattr__(self, name: str):
        return getattr(self.inner, name)


def _seed_fts(tmp_path: Path) -> tuple[SQLiteAdapter, _CapturingDb]:
    db = SQLiteAdapter(str(tmp_path / "plans.db"))
    DatabaseManager(db).ensure_all()
    SqliteIndexWriter(db).write_plan(
        DocumentIndexPlan(
            doc_id="d1",
            file_path="TDM/A-001.pdf",
            file_hash="h1",
            file_size=10,
            last_modified="2026-01-01",
            page_count=1,
            indexed_at="2026-01-01",
            pages=(PageRecord(1, "Centrifugal pump maintenance", "centrifugal pump maintenance"),),
        )
    )
    return db, _CapturingDb(db)


def test_fts_page_query_has_no_window_count(tmp_path: Path) -> None:
    db, capture = _seed_fts(tmp_path)
    try:
        backend = FTS5SearchBackend(capture)  # type: ignore[arg-type]
        results, total = backend._search_and_count("pump", SearchFilters(), limit=10, offset=0)
        assert results and total == 1
        doc_queries = [q for q in capture.queries if "document_search_fts" in q]
        assert doc_queries
        assert any("COUNT(DISTINCT d.doc_id)" in q for q in doc_queries)
        assert all("GROUP BY doc_id" not in q for q in doc_queries)
        assert all("COUNT(*) OVER" not in q for q in capture.queries)
    finally:
        db.close()


def test_family_members_secondary_join_uses_index(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "plan_secondary.db"))
    DatabaseManager(db).ensure_all()
    try:
        rows = db.execute(
            "EXPLAIN QUERY PLAN "
            "SELECT m.doc_id FROM document_family_members m "
            "JOIN documents d ON d.doc_id = m.doc_id "
            "WHERE m.family_id = ? AND m.role = ?",
            ("fam", "official"),
        )
        plan = " ".join(str(row[-1]) for row in rows).lower()
        assert "idx_family_members_family" in plan
    finally:
        db.close()


def test_tags_only_filter_uses_tag_evidence_index(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "plan_tags.db"))
    DatabaseManager(db).ensure_all()
    try:
        rows = db.execute(
            "EXPLAIN QUERY PLAN "
            "SELECT d.doc_id FROM documents d WHERE EXISTS ("
            "SELECT 1 FROM tag_evidence te WHERE te.doc_id = d.doc_id "
            "AND te.tag LIKE ? ESCAPE '\\')",
            ("1550-XV%",),
        )
        plan = " ".join(str(row[-1]) for row in rows).lower()
        assert "idx_tag_evidence_tag_doc" in plan or "idx_tag_evidence_doc" in plan
    finally:
        db.close()


def test_document_date_sort_uses_covering_index(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "plan_date.db"))
    DatabaseManager(db).ensure_all()
    try:
        rows = db.execute(
            "EXPLAIN QUERY PLAN "
            "SELECT doc_id FROM documents ORDER BY last_modified DESC, doc_id LIMIT 50"
        )
        plan = " ".join(str(row[-1]) for row in rows).lower()
        assert "idx_documents_last_modified" in plan
    finally:
        db.close()
