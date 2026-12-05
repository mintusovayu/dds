"""Stage 3: переход v17 (legacy FTS) → v18 (external content)."""

from __future__ import annotations

from pathlib import Path

from dds_core.domain.text_normalization import normalize_text
from dds_core.infrastructure.database import (
    _SCHEMA_TEXT_INDEX_FTS_LEGACY,
    CURRENT_SCHEMA_VERSION,
    DatabaseManager,
)
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


def test_v17_to_v18_external_fts(tmp_path: Path) -> None:
    path = tmp_path / "stage3.db"
    adapter = SQLiteAdapter(str(path))
    try:
        DatabaseManager(adapter).ensure_all()
        # Simulate v17: remove external FTS/triggers, restore legacy FTS,
        # keep page_text and set schema version back to 17.
        for trigger in ("page_text_ai", "page_text_ad", "page_text_au"):
            adapter.execute_write(f"DROP TRIGGER IF EXISTS {trigger}")
        adapter.execute_write("DROP TABLE text_index_fts")
        adapter.execute_write(
            "ALTER TABLE page_text ADD COLUMN normalized_text TEXT NOT NULL DEFAULT ''"
        )
        adapter.execute_write(_SCHEMA_TEXT_INDEX_FTS_LEGACY)
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d1','x.pdf','h1',1,1,'','')"
        )
        adapter.execute_write(
            "INSERT INTO page_text(doc_id,page_number,text_content,normalized_text) "
            "VALUES ('d1',0,'гидро','')"
        )
        adapter.execute_write(
            "INSERT INTO text_index_fts(doc_id,page_number,text_content,normalized_text) "
            "VALUES ('d1',0,'гидро',?)",
            (normalize_text("гидро"),),
        )
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version,applied_at,description) "
            "VALUES (17,datetime('now'),'test v17')"
        )
        manager = DatabaseManager(adapter)
        manager.migrate()
        assert manager.get_schema_version() == CURRENT_SCHEMA_VERSION
        sql = adapter.execute("SELECT sql FROM sqlite_master WHERE name='text_index_fts'")[0][0]
        assert "contentless_delete=1" in str(sql)
        columns = {
            str(row[1]) for row in adapter.execute("PRAGMA table_info(page_text)")
        }
        assert "normalized_text" not in columns
        assert "document_search_fts" in {
            str(row[0]) for row in adapter.execute("SELECT name FROM sqlite_master")
        }
        assert FTS5SearchBackend(adapter).search("гидро")
    finally:
        adapter.close()
