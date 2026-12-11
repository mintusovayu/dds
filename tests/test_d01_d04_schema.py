"""D-01/D-04: contentless page FTS, doc-level FTS, schema v30."""

from __future__ import annotations

from pathlib import Path

from dds_core.domain.index_plan import DocumentIndexPlan, PageRecord
from dds_core.domain.models import SearchFilters
from dds_core.domain.text_normalization import normalize_text
from dds_core.infrastructure.database import (
    _SCHEMA_PAGE_TEXT_TRIGGERS,
    _SCHEMA_TEXT_INDEX_FTS,
    CURRENT_SCHEMA_VERSION,
    DatabaseManager,
)
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter
from tools.migrate_v30 import main as migrate_v30_main


def _make_v29_db(path: Path) -> None:
    """Создаёт БД в реальной форме v29 (external FTS + normalized)."""
    db = SQLiteAdapter(str(path))
    try:
        DatabaseManager(db).ensure_all()
        db.execute_write("DROP TABLE IF EXISTS document_search_fts")
        db.execute_write("DROP TABLE IF EXISTS text_index_fts")
        db.execute_write("ALTER TABLE page_text ADD COLUMN normalized_text TEXT NOT NULL DEFAULT ''")
        db.execute_write(_SCHEMA_TEXT_INDEX_FTS)
        for trigger in _SCHEMA_PAGE_TEXT_TRIGGERS:
            db.execute_write(trigger)
        db.execute_write(
            "INSERT INTO documents(doc_id,file_path,file_hash,file_size,page_count,"
            "indexed_at,last_modified,doc_title) VALUES "
            "('d1','TDM/1800-1410-214-DTL-001-0.pdf','h1',10,2,'2026-01-01',"
            "'2026-01-01','Насосный агрегат')"
        )
        for page, text in enumerate(("гидро корпус", "второй корпус")):
            db.execute_write(
                "INSERT INTO page_text(doc_id,page_number,text_content,normalized_text) "
                "VALUES (?,?,?,?)",
                ("d1", page, text, normalize_text(text)),
            )
        db.execute_write("DELETE FROM schema_version")
        db.execute_write(
            "INSERT INTO schema_version(version,applied_at,description) "
            "VALUES (29,datetime('now'),'test v29')"
        )
    finally:
        db.close()


def test_v29_to_v30_removes_normalized_and_builds_doc_fts(tmp_path: Path) -> None:
    path = tmp_path / "v29.db"
    _make_v29_db(path)
    db = SQLiteAdapter(str(path))
    try:
        DatabaseManager(db).migrate()
        assert db.execute("SELECT MAX(version) FROM schema_version")[0][0] == CURRENT_SCHEMA_VERSION
        cols = {str(row[1]) for row in db.execute("PRAGMA table_info(page_text)")}
        assert "normalized_text" not in cols
        fts_sql = str(
            db.execute("SELECT sql FROM sqlite_master WHERE name='text_index_fts'")[0][0]
        )
        assert "contentless_delete=1" in fts_sql
        assert db.table_exists("document_search_fts")
        assert db.execute("SELECT COUNT(*) FROM page_text")[0][0] == 2

        backend = FTS5SearchBackend(db)
        results, total = backend.search_with_count("гидро", SearchFilters(), limit=10)
        assert total == 1
        assert len(results) == 1
        assert results[0].doc_id == "d1"
        assert results[0].pages[0].snippet
        assert results[0].doc_title == "Насосный агрегат"
        assert backend.count("корпус") == 1
    finally:
        db.close()


def test_contentless_page_fts_is_deleted_and_reindexed(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "contentless.db"))
    try:
        DatabaseManager(db).ensure_all()
        writer = SqliteIndexWriter(db)
        plan = DocumentIndexPlan(
            doc_id="d1",
            file_path="x.pdf",
            file_hash="h1",
            file_size=1,
            last_modified="2026-01-01",
            page_count=2,
            indexed_at="2026-01-01",
            pages=(
                PageRecord(0, "гидро корпус", normalize_text("гидро корпус")),
                PageRecord(1, "второй корпус", normalize_text("второй корпус")),
            ),
        )
        writer.write_plan(plan)
        backend = FTS5SearchBackend(db)
        assert backend.count("гидро") == 1
        assert backend.count("корпус") == 1
        writer.write_plan(
            DocumentIndexPlan(
                doc_id="d1",
                file_path="x.pdf",
                file_hash="h1",
                file_size=1,
                last_modified="2026-01-01",
                page_count=1,
                indexed_at="2026-01-01",
                pages=(PageRecord(0, "новый текст", normalize_text("новый текст")),),
            )
        )
        assert backend.count("гидро") == 0
        assert backend.count("новый") == 1
        writer.remove_document("d1")
        assert backend.count("новый") == 0
        assert db.execute("SELECT COUNT(*) FROM page_text")[0][0] == 0
    finally:
        db.close()


def test_doc_fts_is_one_row_per_document(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "docfts.db"))
    try:
        DatabaseManager(db).ensure_all()
        writer = SqliteIndexWriter(db)
        for doc_id, pages in (
            ("a", ("alpha", "beta")),
            ("b", ("alpha gamma",)),
        ):
            writer.write_plan(
                DocumentIndexPlan(
                    doc_id=doc_id,
                    file_path=f"{doc_id}.pdf",
                    file_hash=f"h-{doc_id}",
                    file_size=1,
                    last_modified="2026-01-01",
                    page_count=len(pages),
                    indexed_at="2026-01-01",
                    pages=tuple(
                        PageRecord(i, text, normalize_text(text))
                        for i, text in enumerate(pages)
                    ),
                )
            )
        rows = db.execute(
            "SELECT COUNT(*) FROM document_search_fts WHERE document_search_fts MATCH 'alpha'"
        )
        assert rows[0][0] == 2
        backend = FTS5SearchBackend(db)
        results, total = backend.search_with_count("alpha", SearchFilters(), limit=10)
        assert total == 2
        assert {item.doc_id for item in results} == {"a", "b"}
    finally:
        db.close()


def test_migrate_v30_cli_makes_backup(tmp_path: Path) -> None:
    path = tmp_path / "cli.db"
    _make_v29_db(path)
    backup_dir = tmp_path / "backups"
    assert (
        migrate_v30_main(
            ["--db", str(path), "--backup-dir", str(backup_dir), "--apply"]
        )
        == 0
    )
    assert list(backup_dir.glob("dds_backup_*.db.xz"))
    db = SQLiteAdapter(str(path))
    try:
        assert db.execute("SELECT MAX(version) FROM schema_version")[0][0] == CURRENT_SCHEMA_VERSION
    finally:
        db.close()


def test_keyset_cursor_returns_disjoint_next_page(tmp_path: Path) -> None:
    from dds_core.application.search_cursor import decode_cursor, encode_cursor

    db = SQLiteAdapter(str(tmp_path / "cursor.db"))
    try:
        DatabaseManager(db).ensure_all()
        writer = SqliteIndexWriter(db)
        for i in range(6):
            writer.write_plan(
                DocumentIndexPlan(
                    doc_id=f"d{i}",
                    file_path=f"d{i}.pdf",
                    file_hash=f"h{i}",
                    file_size=1,
                    last_modified="2026-01-01",
                    page_count=1,
                    indexed_at="2026-01-01",
                    pages=(PageRecord(0, "alpha", "alpha"),),
                )
            )
        backend = FTS5SearchBackend(db)
        first, total = backend.search_with_count("alpha", SearchFilters(), limit=2)
        assert total == 6
        assert len(first) == 2
        cursor = encode_cursor(first[-1].relevance_score, first[-1].doc_id)
        assert decode_cursor(cursor) == (first[-1].relevance_score, first[-1].doc_id)
        second, total2 = backend.search_with_count(
            "alpha", SearchFilters(cursor=cursor), limit=2, offset=999
        )
        assert total2 == 6
        assert len(second) == 2
        assert {item.doc_id for item in first}.isdisjoint({item.doc_id for item in second})
    finally:
        db.close()


def test_invalid_cursor_falls_back_to_offset(tmp_path: Path) -> None:
    from dds_core.application.search_cursor import decode_cursor

    assert decode_cursor("not-a-cursor") is None
    db = SQLiteAdapter(str(tmp_path / "badcursor.db"))
    try:
        DatabaseManager(db).ensure_all()
        SqliteIndexWriter(db).write_plan(
            DocumentIndexPlan(
                doc_id="d1",
                file_path="d1.pdf",
                file_hash="h1",
                file_size=1,
                last_modified="2026-01-01",
                page_count=1,
                indexed_at="2026-01-01",
                pages=(PageRecord(0, "alpha", "alpha"),),
            )
        )
        backend = FTS5SearchBackend(db)
        results = backend.search("alpha", SearchFilters(cursor="bad"), limit=10)
        assert [item.doc_id for item in results] == ["d1"]
    finally:
        db.close()


def test_index_status_detects_doc_and_page_fts_mismatch(tmp_path: Path) -> None:
    db = SQLiteAdapter(str(tmp_path / "parity.db"))
    try:
        manager = DatabaseManager(db)
        manager.ensure_all()
        SqliteIndexWriter(db).write_plan(
            DocumentIndexPlan(
                doc_id="d1",
                file_path="d1.pdf",
                file_hash="h1",
                file_size=1,
                last_modified="2026-01-01",
                page_count=1,
                indexed_at="2026-01-01",
                pages=(PageRecord(0, "гидро", normalize_text("гидро")),),
            )
        )
        assert manager.index_status().requires_reindex is False
        db.execute_write("DELETE FROM document_search_fts")
        assert manager.index_status().requires_reindex is True
        SqliteIndexWriter(db).write_plan(
            DocumentIndexPlan(
                doc_id="d1",
                file_path="d1.pdf",
                file_hash="h1",
                file_size=1,
                last_modified="2026-01-01",
                page_count=1,
                indexed_at="2026-01-01",
                pages=(PageRecord(0, "гидро", normalize_text("гидро")),),
            )
        )
        db.execute_write("DELETE FROM text_index_fts")
        assert manager.index_status().requires_reindex is True
    finally:
        db.close()
