"""Stage 2: миграция на external-content FTS5."""

from __future__ import annotations

from pathlib import Path

from dds_core.domain.text_normalization import normalize_text
from dds_core.infrastructure.database import (
    _SCHEMA_TEXT_INDEX_FTS_LEGACY,
    DatabaseManager,
)
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from tools.migrate_external_fts import migrate


def _seed(path: Path) -> None:
    adapter = SQLiteAdapter(str(path))
    try:
        # Simulate a v17 source: legacy FTS with text_content, no triggers.
        DatabaseManager(adapter).ensure_core_schema()
        adapter.execute_write("DROP TABLE IF EXISTS text_index_fts")
        adapter.execute_write(_SCHEMA_TEXT_INDEX_FTS_LEGACY)
        adapter.execute_write("DELETE FROM schema_version")
        adapter.execute_write(
            "INSERT INTO schema_version(version,applied_at,description) "
            "VALUES (17,datetime('now'),'test v17')"
        )
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d1','TDM/1800-1410-214-DTL-001-0.pdf','h1',10,1,'','')"
        )
        adapter.execute_write(
            "INSERT INTO page_text(doc_id,page_number,text_content) VALUES ('d1',0,'гидро корпус')"
        )
        adapter.execute_write(
            "INSERT INTO text_index_fts(doc_id,page_number,text_content,normalized_text) "
            "VALUES ('d1',0,'гидро корпус','гидpo kopnyc')"
        )
    finally:
        adapter.close()


def test_external_fts_migration_preserves_search_and_triggers(tmp_path: Path) -> None:
    path = tmp_path / "stage2.db"
    _seed(path)
    result = migrate(str(path))
    assert result["pages"] == 1
    assert result["fts_rows"] == 1
    assert result["missing_normalized"] == 0

    adapter = SQLiteAdapter(str(path))
    try:
        assert (
            adapter.execute("SELECT normalized_text FROM page_text WHERE doc_id='d1'")[0][0]
            == "гидpo kopnyc"
        )
        assert (
            adapter.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='text_index_page_map'")[
                0
            ][0]
            == 0
        )
        assert adapter.execute(
            "SELECT COUNT(*) FROM text_index_fts WHERE text_index_fts MATCH 'гидpo'"
        )[0][0] == 1
        # Триггер должен индексировать новую страницу без прямого INSERT FTS.
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d2','TDM/1800-1410-214-DTL-002-0.pdf','h2',10,1,'','')"
        )
        adapter.execute_write(
            "INSERT INTO page_text(doc_id,page_number,text_content,normalized_text) "
            "VALUES ('d2',0,'второй корпус',?)",
            (normalize_text("второй корпус"),),
        )
        assert adapter.execute(
            f"SELECT COUNT(*) FROM text_index_fts WHERE text_index_fts MATCH '{normalize_text('второй')}'"
        )[0][0] == 1
    finally:
        adapter.close()
