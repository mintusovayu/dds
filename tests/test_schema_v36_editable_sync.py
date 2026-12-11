"""Schema v36: editable is canonical and native is an updatable view."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.database import (
    _SCHEMA_DOCUMENT_NATIVE_FILES,
    DatabaseManager,
)
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_editable_file_repository import (
    SqliteEditableFileRepository,
)
from dds_core.infrastructure.sqlite_native_file_repository import (
    SqliteNativeFileRepository,
)


def _native_rows(adapter: SQLiteAdapter) -> list[tuple]:
    return list(
        adapter.execute(
            "SELECT doc_id,file_path,extension FROM document_native_files ORDER BY doc_id"
        )
    )


def test_v36_migrates_table_to_view_and_backfills_native_rows(tmp_path: Path) -> None:
    adapter = SQLiteAdapter(str(tmp_path / "v36.db"))
    try:
        manager = DatabaseManager(adapter)
        manager.ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d1','a.pdf','h1',1,1,'',''),('d2','b.pdf','h2',1,1,'','')"
        )
        # Simulate a v35 database: replace the view with the legacy table.
        adapter.execute_write("DROP VIEW document_native_files")
        for trigger in ("trg_native_view_ai", "trg_native_view_ad", "trg_native_view_au"):
            adapter.execute_write(f"DROP TRIGGER IF EXISTS {trigger}")
        adapter.execute_write(_SCHEMA_DOCUMENT_NATIVE_FILES)
        adapter.execute_write(
            "INSERT INTO document_native_files "
            "(doc_id,file_path,extension,file_size,match_kind,confidence,updated_at) "
            "VALUES ('d1','legacy.docx','.docx',1,'exact',1.0,'t')"
        )
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version,applied_at,description) "
            "VALUES (35,datetime('now'),'test v35')"
        )
        manager.migrate()
        assert manager.get_schema_version() == 36
        assert (
            adapter.execute("SELECT type FROM sqlite_master WHERE name='document_native_files'")[0][
                0
            ]
            == "view"
        )
        assert _native_rows(adapter) == [("d1", "legacy.docx", ".docx")]
        assert (
            SqliteEditableFileRepository(adapter).primary_for_doc("d1").file_path == "legacy.docx"
        )
    finally:
        adapter.close()


def test_native_view_writes_through_to_editable(tmp_path: Path) -> None:
    adapter = SQLiteAdapter(str(tmp_path / "view.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES ('d','a.pdf','h',1,1,'','')"
        )
        editable = SqliteEditableFileRepository(adapter)
        native = SqliteNativeFileRepository(adapter)
        editable.replace_all(
            [("d", "a_NATIVE.docx", ".docx", "primary_native", "", 1, 1, "exact", 1.0, "t")]
        )
        assert native.for_doc("d").file_path == "a_NATIVE.docx"
        native.replace_all([("d", "b.xlsx", ".xlsx", 1, "exact", 1.0, "t2")])
        assert editable.primary_for_doc("d").file_path == "b.xlsx"
        adapter.execute_write(
            "UPDATE document_native_files SET file_path='c.doc', extension='.doc' "
            "WHERE doc_id='d'"
        )
        assert editable.primary_for_doc("d").file_path == "c.doc"
        adapter.execute_write("DELETE FROM document_native_files WHERE doc_id='d'")
        assert native.for_doc("d") is None
        assert editable.primary_for_doc("d") is None
    finally:
        adapter.close()
