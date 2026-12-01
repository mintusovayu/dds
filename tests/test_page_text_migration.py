"""Read-model ``page_text`` в схеме v18."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.domain.index_plan import DocumentIndexPlan, PageRecord
from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION, DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_repository import SqliteDocumentRepository
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter


@pytest.fixture
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    adapter = SQLiteAdapter(str(tmp_path / "page_text.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


def _insert_document(db: SQLiteAdapter, doc_id: str) -> None:
    db.execute_write(
        "INSERT OR REPLACE INTO documents "
        "(doc_id, file_path, file_hash, file_size, page_count, "
        " indexed_at, last_modified, cached_size, cached_mtime) "
        "VALUES (?, ?, ?, 1, 1, 'now', 'now', 1, 'now')",
        (doc_id, f"{doc_id}.pdf", f"hash-{doc_id}"),
    )


def test_fresh_db_creates_empty_page_text(db: SQLiteAdapter) -> None:
    assert db.table_exists("page_text")
    assert db.execute("SELECT count(*) FROM page_text")[0][0] == 0
    assert db.execute("SELECT MAX(version) FROM schema_version")[0][0] == CURRENT_SCHEMA_VERSION


def test_repository_reads_from_page_text(db: SQLiteAdapter) -> None:
    _insert_document(db, "doc-1")
    db.execute_write(
        "INSERT INTO page_text (doc_id, page_number, text_content, normalized_text) "
        "VALUES ('doc-1', 0, 'page-text', 'page-text')"
    )
    repository = SqliteDocumentRepository(db)
    assert repository.get_page_text("doc-1", 0) == "page-text"


def test_writer_writes_and_removes_page_text(db: SQLiteAdapter) -> None:
    writer = SqliteIndexWriter(db)
    plan = DocumentIndexPlan(
        doc_id="doc-1",
        file_path="doc-1.pdf",
        file_hash="hash-1",
        file_size=10,
        last_modified="2026-01-01T00:00:00+00:00",
        page_count=2,
        indexed_at="2026-01-01T00:00:00+00:00",
        pages=(PageRecord(0, "p0", "p0"), PageRecord(1, "p1", "p1")),
    )
    writer.write_plan(plan)
    rows = db.execute(
        "SELECT page_number, text_content FROM page_text "
        "WHERE doc_id = 'doc-1' ORDER BY page_number"
    )
    assert rows == [(0, "p0"), (1, "p1")]
    writer.remove_document("doc-1")
    assert db.execute("SELECT count(*) FROM page_text")[0][0] == 0
