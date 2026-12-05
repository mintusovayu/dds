"""Schema v32 and SQLite DWG text repository/FTS tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from dds_core.domain.dwg_text import correlate_text_units
from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION, DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_dwg_text_repository import SqliteDwgTextRepository
from tests.dwg.helpers import make_artifact


def _adapter(tmp_path: Path) -> SQLiteAdapter:
    adapter = SQLiteAdapter(str(tmp_path / "dwg-text.db"))
    DatabaseManager(adapter).ensure_all()
    return adapter


def _insert_document(adapter: SQLiteAdapter, doc_id: str = "doc-1") -> None:
    adapter.execute_write(
        "INSERT INTO documents(doc_id,file_path,file_hash,file_size,page_count,"
        "indexed_at,last_modified) VALUES (?,?,?,?,?,datetime('now'),datetime('now'))",
        (doc_id, "doc.pdf", "a" * 64, 10, 1),
    )


def test_schema_v32_creates_dwg_text_objects(tmp_path: Path) -> None:
    adapter = _adapter(tmp_path)
    try:
        assert CURRENT_SCHEMA_VERSION == 32
        assert adapter.execute("SELECT MAX(version) FROM schema_version")[0][0] == 32
        for name in ("dwg_text_documents", "dwg_text_units", "dwg_text_fts"):
            assert adapter.table_exists(name), name
        assert adapter.execute(
            "SELECT 1 FROM sqlite_master WHERE name='idx_dwg_text_units_doc'"
        )
    finally:
        adapter.close()


def test_repository_replaces_units_and_searches_fts(tmp_path: Path) -> None:
    adapter = _adapter(tmp_path)
    try:
        _insert_document(adapter)
        artifact = make_artifact(text="НАСОС 1550-XV-0008")
        correlation = correlate_text_units(
            artifact.file.path, artifact.text_units, ("Насос 1550-XV-0008",)
        )
        repository = SqliteDwgTextRepository(adapter)
        repository.replace_document("doc-1", artifact, correlation)
        assert adapter.execute("SELECT COUNT(*) FROM dwg_text_units")[0][0] == 1
        assert adapter.execute("SELECT COUNT(*) FROM dwg_text_fts")[0][0] == 1
        hits = repository.search("насос")
        assert hits and hits[0]["doc_id"] == "doc-1"
        assert "НАСОС" in hits[0]["snippet"]
        assert repository.search("") == []
        # Replacement must not duplicate units/doc metrics.
        repository.replace_document("doc-1", artifact, correlation)
        assert adapter.execute("SELECT COUNT(*) FROM dwg_text_units")[0][0] == 1
        assert adapter.execute("SELECT COUNT(*) FROM dwg_text_documents")[0][0] == 1
    finally:
        adapter.close()


def test_repository_uses_foreign_key(tmp_path: Path) -> None:
    adapter = _adapter(tmp_path)
    try:
        artifact = make_artifact()
        correlation = correlate_text_units(artifact.file.path, artifact.text_units, ("НАСОС",))
        repository = SqliteDwgTextRepository(adapter)
        import pytest

        with pytest.raises(sqlite3.IntegrityError):
            repository.replace_document("missing", artifact, correlation)
    finally:
        adapter.close()


def test_v31_to_v32_migration_adds_tables(tmp_path: Path) -> None:
    adapter = _adapter(tmp_path)
    try:
        for name in ("dwg_text_documents", "dwg_text_units", "dwg_text_fts"):
            adapter.execute_write(f"DROP TABLE {name}")
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version,applied_at,description) "
            "VALUES (31,datetime('now'),'test v31')"
        )
        DatabaseManager(adapter).migrate()
        assert adapter.execute("SELECT MAX(version) FROM schema_version")[0][0] == 32
        assert adapter.table_exists("dwg_text_units")
    finally:
        adapter.close()


def test_sqlite_page_text_source_orders_pages(tmp_path: Path) -> None:
    from dds_core.infrastructure.sqlite_page_text_source import SqlitePageTextSource

    adapter = _adapter(tmp_path)
    try:
        _insert_document(adapter)
        adapter.execute_write(
            "INSERT INTO page_text(doc_id,page_number,text_content) VALUES (?,?,?)",
            ("doc-1", 2, "второй"),
        )
        adapter.execute_write(
            "INSERT INTO page_text(doc_id,page_number,text_content) VALUES (?,?,?)",
            ("doc-1", 1, "первый"),
        )
        assert SqlitePageTextSource(adapter).page_texts_for_doc("doc-1") == ("первый", "второй")
    finally:
        adapter.close()


def test_replace_document_rolls_back_on_unit_insert_failure(tmp_path: Path) -> None:
    import pytest

    adapter = _adapter(tmp_path)
    try:
        _insert_document(adapter)
        repository = SqliteDwgTextRepository(adapter)
        old = make_artifact(text="СТАРЫЙ")
        old_corr = correlate_text_units(old.file.path, old.text_units, ("СТАРЫЙ",))
        repository.replace_document("doc-1", old, old_corr)
        new = make_artifact(text="НОВЫЙ")
        new_corr = correlate_text_units(new.file.path, new.text_units, ("НОВЫЙ",))
        adapter.execute_write(
            "CREATE TRIGGER fail_dwg_unit BEFORE INSERT ON dwg_text_units "
            "BEGIN SELECT RAISE(ABORT, 'injected failure'); END"
        )
        with pytest.raises(sqlite3.IntegrityError):
            repository.replace_document("doc-1", new, new_corr)
        assert adapter.execute("SELECT COUNT(*) FROM dwg_text_units")[0][0] == 1
        assert adapter.execute("SELECT clean_text FROM dwg_text_units")[0][0] == "СТАРЫЙ"
    finally:
        adapter.close()


def test_document_delete_removes_fts_orphans(tmp_path: Path) -> None:
    adapter = _adapter(tmp_path)
    try:
        _insert_document(adapter)
        artifact = make_artifact()
        correlation = correlate_text_units(
            artifact.file.path, artifact.text_units, ("НАСОС",)
        )
        SqliteDwgTextRepository(adapter).replace_document("doc-1", artifact, correlation)
        assert adapter.execute("SELECT COUNT(*) FROM dwg_text_fts")[0][0] == 1
        adapter.execute_write("DELETE FROM documents WHERE doc_id = ?", ("doc-1",))
        assert adapter.execute("SELECT COUNT(*) FROM dwg_text_units")[0][0] == 0
        assert adapter.execute("SELECT COUNT(*) FROM dwg_text_fts")[0][0] == 0
    finally:
        adapter.close()


def test_search_documents_applies_document_offset_and_total(tmp_path: Path) -> None:
    adapter = _adapter(tmp_path)
    try:
        repository = SqliteDwgTextRepository(adapter)
        for index, text in ((1, "насос первый"), (2, "насос второй"), (3, "насос третий")):
            doc_id = f"doc-{index}"
            adapter.execute_write(
                "INSERT INTO documents(doc_id,file_path,file_hash,file_size,page_count,"
                "indexed_at,last_modified) VALUES (?,?,?,?,?,datetime('now'),datetime('now'))",
                (doc_id, f"{doc_id}.pdf", str(index) * 64, 10, 1),
            )
            artifact = make_artifact(text=text)
            correlation = correlate_text_units(
                artifact.file.path, artifact.text_units, (text,)
            )
            repository.replace_document(doc_id, artifact, correlation)
        first, total = repository.search_documents("насос", limit=2, offset=0)
        assert total == 3
        assert len(first) == 2
        assert all(item["hits"] for item in first)
        second, second_total = repository.search_documents("насос", limit=2, offset=2)
        assert second_total == 3
        assert len(second) == 1
        assert repository.search_documents("", limit=2) == ([], 0)
    finally:
        adapter.close()
