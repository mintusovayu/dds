"""Stage 1: NOCASE-индекс и миграция схемы v17."""

from __future__ import annotations

from pathlib import Path

from dds_core.infrastructure.database import (
    CURRENT_SCHEMA_VERSION,
    DatabaseManager,
)
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


def test_nocase_path_index_is_created_by_migration(tmp_path: Path) -> None:
    path = tmp_path / "stage1.db"
    adapter = SQLiteAdapter(str(path))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write("DROP INDEX IF EXISTS idx_documents_path_nocase")
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version, applied_at, description) "
            "VALUES (16, datetime('now'), 'test v16')"
        )
        manager = DatabaseManager(adapter)
        manager.migrate()
        assert manager.get_schema_version() == CURRENT_SCHEMA_VERSION
        sql = adapter.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' AND name='idx_documents_path_nocase'"
        )
        assert sql and "COLLATE NOCASE" in str(sql[0][0])
        for index in range(100):
            adapter.execute_write(
                "INSERT OR IGNORE INTO documents "
                "(doc_id,file_path,file_hash,file_size,page_count,indexed_at,last_modified) "
                "VALUES (?,?,?,1,1,'','')",
                (f"doc-{index}", f"TDM/{index:04d}.pdf", f"hash-{index}"),
            )
        plan = adapter.execute(
            "EXPLAIN QUERY PLAN SELECT doc_id,file_path,last_modified "
            "FROM documents INDEXED BY idx_documents_path_nocase "
            "ORDER BY file_path COLLATE NOCASE LIMIT 16"
        )
        assert "idx_documents_path_nocase" in str(plan)
    finally:
        adapter.close()
