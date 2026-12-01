"""Stage 2: сборка отдельной external-content FTS БД."""

from __future__ import annotations

from pathlib import Path

from dds_core.domain.text_normalization import normalize_text
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from tools.build_external_fts_db import build


def _source(path: Path) -> None:
    adapter = SQLiteAdapter(str(path))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d1','TDM/1800-1410-214-DTL-001-0.pdf','h1',10,1,'','')"
        )
        adapter.execute_write(
            "INSERT INTO page_text(doc_id,page_number,text_content,normalized_text) "
            "VALUES ('d1',0,'гидро корпус',?)",
            (normalize_text("гидро корпус"),),
        )
    finally:
        adapter.close()


def test_builder_creates_external_fts_and_copies_names(tmp_path: Path) -> None:
    src = tmp_path / "src.db"
    out = tmp_path / "out.db"
    _source(src)
    result = build(str(src), str(out))
    assert result["pages"] == 1
    assert result["fts_rows"] == 1
    assert result["missing_normalized"] == 0
    adapter = SQLiteAdapter(str(out))
    try:
        assert adapter.execute("SELECT normalized_text FROM page_text WHERE doc_id='d1'")[0][
            0
        ] == normalize_text("гидро корпус")
        backend = FTS5SearchBackend(adapter)
        assert len(backend.search("гидро")) == 1
        assert (
            adapter.execute("SELECT count(*) FROM sqlite_master WHERE name='text_index_page_map'")[
                0
            ][0]
            == 0
        )
    finally:
        adapter.close()
