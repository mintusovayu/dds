"""Schema v19: audit-таблица DWG → PDF."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION, DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


def _adapter(tmp_path: Path) -> SQLiteAdapter:
    adapter = SQLiteAdapter(str(tmp_path / "stage3.db"))
    DatabaseManager(adapter).ensure_all()
    return adapter


def test_schema_v19_table_and_index(tmp_path: Path) -> None:
    adapter = _adapter(tmp_path)
    try:
        assert (
            adapter.execute("SELECT MAX(version) FROM schema_version")[0][0]
            == CURRENT_SCHEMA_VERSION
        )
        assert adapter.table_exists("document_dwg_pdf_links")
        assert adapter.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' "
            "AND name='idx_document_dwg_pdf_links_pdf'"
        )
        assert CURRENT_SCHEMA_VERSION == 38
    finally:
        adapter.close()


def test_v18_to_v20_migration(tmp_path: Path) -> None:
    adapter = _adapter(tmp_path)
    try:
        adapter.execute_write("DROP INDEX idx_document_dwg_pdf_links_pdf")
        adapter.execute_write("DROP TABLE document_dwg_pdf_links")
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version,applied_at,description) "
            "VALUES (18,datetime('now'),'test v18')"
        )
        DatabaseManager(adapter).migrate()
        assert (
            adapter.execute("SELECT MAX(version) FROM schema_version")[0][0]
            == CURRENT_SCHEMA_VERSION
        )
        assert adapter.table_exists("document_dwg_pdf_links")
    finally:
        adapter.close()


def test_editable_table_is_created_by_migration_from_v13(tmp_path: Path) -> None:
    adapter = SQLiteAdapter(str(tmp_path / "v13.db"))
    try:
        manager = DatabaseManager(adapter)
        manager.ensure_all()
        adapter.execute_write("DROP VIEW IF EXISTS document_native_files")
        for trigger in ("trg_native_view_ai", "trg_native_view_ad", "trg_native_view_au"):
            adapter.execute_write(f"DROP TRIGGER IF EXISTS {trigger}")
        adapter.execute_write("DROP TABLE IF EXISTS document_editable_files")
        adapter.execute_write("DELETE FROM schema_version WHERE version > 13")
        manager.migrate()
        assert adapter.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='document_editable_files'"
        )
        assert manager.get_schema_version() == CURRENT_SCHEMA_VERSION
    finally:
        adapter.close()
