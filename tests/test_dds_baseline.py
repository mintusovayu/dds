"""Stage 0 baseline tool: read-only behavior and report shape."""

from __future__ import annotations

from pathlib import Path

from dds_core.domain.text_normalization import normalize_text
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from tools.dds_baseline import ReadOnlyDB, build_queries, run_baseline


def _seed(path: Path) -> None:
    adapter = SQLiteAdapter(str(path))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d1','TDM/1800-1410-214-DTL-001-0.pdf','h1',10,1,'','2026-01-01')"
        )
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d2','TDM/1800-1410-214-DTL-002-0.pdf','h2',10,1,'','2026-01-02')"
        )
        adapter.execute_write(
            "INSERT INTO document_families (family_id,family_key,project_code,"
            "object_code,discipline_code,document_type,sequence_code,"
            "created_at,updated_at) VALUES "
            "('f1','1800-1410-214-DTL-001','1800','1410','214','DTL','001','','')"
        )
        adapter.execute_write(
            "INSERT INTO document_family_members (doc_id,family_id,role,"
            "official_revision,construction_kind,construction_number,"
            "construction_revision,parse_source,parse_confidence) VALUES "
            "('d1','f1','official','0','','','','filename',1.0)"
        )
        adapter.execute_write(
            "INSERT INTO page_text (doc_id,page_number,text_content) VALUES ('d1',0,'гидро корпус')"
        )
        rowid = int(
            adapter.execute(
                "SELECT rowid FROM page_text WHERE doc_id='d1' AND page_number=0"
            )[0][0]
        )
        adapter.execute_write(
            "INSERT INTO text_index_fts(rowid, normalized_text) VALUES (?, ?)",
            (rowid, normalize_text("гидро корпус")),
        )
        doc_rowid = int(
            adapter.execute("SELECT rowid FROM documents WHERE doc_id='d1'")[0][0]
        )
        adapter.execute_write(
            "INSERT INTO document_search_fts(rowid, normalized_text) VALUES (?, ?)",
            (doc_rowid, normalize_text("TDM/1800-1410-214-DTL-001-0.pdf гидро корпус")),
        )
    finally:
        adapter.close()


def test_baseline_is_read_only_and_reports_queries(tmp_path: Path) -> None:
    path = tmp_path / "baseline.db"
    _seed(path)
    before = path.stat().st_mtime_ns
    result = run_baseline(str(path), limit=5, concurrent=2, query_timeout=5)
    after = path.stat().st_mtime_ns
    assert before == after
    assert result["meta"]["counts"]["documents"] == 2
    assert result["meta"]["counts"]["page_text"] == 1
    assert result["search"]["queries"] == 5
    assert "family_range" in result
    assert "empty_search" in result
    assert result["concurrent_family"]["errors"] == 0
    # No WAL/SHM sidecars must be created by an immutable read.
    assert not (tmp_path / "baseline.db-wal").exists()


def test_build_queries_is_deterministic_and_corpus_based(tmp_path: Path) -> None:
    path = tmp_path / "queries.db"
    _seed(path)
    db = ReadOnlyDB(str(path))
    try:
        first = build_queries(db, 100)
        second = build_queries(db, 100)
    finally:
        db.close()
    assert first == second
    assert len(first) == 100
    assert any("1800-1410-214" in query for query in first)
