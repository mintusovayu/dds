"""Тесты read-model ``page_text`` и миграции v8 (ADR-010).

Проверяют:

1. миграция v7 → v8 заполняет ``page_text`` из ``text_index_fts``;
2. новая БД создаёт пустую ``page_text``;
3. ``SqliteDocumentRepository.get_page_text`` читает из
   ``page_text``, а не из FTS;
4. ``SqliteIndexWriter`` пишет и удаляет строки ``page_text``.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.domain.index_plan import DocumentIndexPlan, PageRecord
from dds_core.infrastructure.database import (
    CURRENT_SCHEMA_VERSION,
    DatabaseManager,
)
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_repository import (
    SqliteDocumentRepository,
)
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter


@pytest.fixture
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    """Временная БД с актуальной схемой."""
    adapter = SQLiteAdapter(str(tmp_path / "page_text.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


def _insert_document(db: SQLiteAdapter, doc_id: str) -> None:
    """Минимальная запись ``documents`` для FK."""
    db.execute_write(
        "INSERT OR REPLACE INTO documents "
        "(doc_id, file_path, file_hash, file_size, page_count, "
        " indexed_at, last_modified, cached_size, cached_mtime) "
        "VALUES (?, ?, ?, 1, 1, 'now', 'now', 1, 'now')",
        (doc_id, f"{doc_id}.pdf", f"hash-{doc_id}"),
    )


def _insert_fts_page(db: SQLiteAdapter, doc_id: str, page: int, text: str) -> None:
    """Вставка страницы в FTS (источник миграции)."""
    db.execute_write(
        "INSERT INTO text_index_fts "
        "(doc_id, page_number, text_content, normalized_text) "
        "VALUES (?, ?, ?, ?)",
        (doc_id, page, text, text.lower()),
    )


def test_migration_v8_backfills_page_text(db: SQLiteAdapter) -> None:
    """v7 → v8: тексты страниц копируются из FTS."""
    _insert_document(db, "doc-1")
    _insert_fts_page(db, "doc-1", 0, "hello")
    _insert_fts_page(db, "doc-1", 1, "world")

    # Откат к v7: удаляем read-model и расширенные поля scan_errors,
    # затем понижаем версию (иначе v9 ALTER увидит существующие
    # колонки).
    db.execute_write("DROP TABLE page_text")
    db.execute_write("DROP TABLE scan_metrics")
    db.execute_write("DROP TABLE scan_errors")
    db.execute_write(
        "CREATE TABLE scan_errors ("
        " error_id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " scan_id INTEGER NOT NULL,"
        " doc_id TEXT,"
        " file_path TEXT NOT NULL,"
        " stage TEXT NOT NULL,"
        " error_code TEXT NOT NULL,"
        " message TEXT NOT NULL DEFAULT '',"
        " occurred_at TEXT NOT NULL,"
        " FOREIGN KEY (scan_id) REFERENCES scan_state(scan_id) ON DELETE CASCADE)"
    )
    db.execute_write("DELETE FROM schema_version")
    db.execute_write(
        "INSERT INTO schema_version (version, applied_at, description) "
        "VALUES (7, datetime('now'), 'simulated v7')"
    )

    DatabaseManager(db).ensure_all()

    version = db.execute("SELECT MAX(version) FROM schema_version")[0][0]
    rows = db.execute(
        "SELECT page_number, text_content FROM page_text "
        "WHERE doc_id = 'doc-1' ORDER BY page_number"
    )
    assert int(version) == CURRENT_SCHEMA_VERSION
    assert db.table_exists("document_identifiers")
    assert db.table_exists("identifier_fts")
    assert rows == [(0, "hello"), (1, "world")]


def test_fresh_db_creates_empty_page_text(db: SQLiteAdapter) -> None:
    """Новая БД: таблица существует и пуста."""
    assert db.table_exists("page_text")
    assert db.execute("SELECT count(*) FROM page_text")[0][0] == 0


def test_repository_reads_from_page_text(db: SQLiteAdapter) -> None:
    """Репозиторий читает read-model, а не FTS."""
    _insert_document(db, "doc-1")
    _insert_fts_page(db, "doc-1", 0, "fts-text")
    db.execute_write(
        "INSERT INTO page_text (doc_id, page_number, text_content) VALUES ('doc-1', 0, 'page-text')"
    )

    repository = SqliteDocumentRepository(db)
    assert repository.get_page_text("doc-1", 0) == "page-text"


def test_writer_writes_and_removes_page_text(db: SQLiteAdapter) -> None:
    """``write_plan`` пишет ``page_text``; ``remove_document`` чистит."""
    writer = SqliteIndexWriter(db)
    plan = DocumentIndexPlan(
        doc_id="doc-1",
        file_path="doc-1.pdf",
        file_hash="hash-1",
        file_size=10,
        last_modified="2026-01-01T00:00:00+00:00",
        page_count=2,
        indexed_at="2026-01-01T00:00:00+00:00",
        pages=(
            PageRecord(0, "p0", "p0"),
            PageRecord(1, "p1", "p1"),
        ),
    )

    writer.write_plan(plan)
    rows = db.execute(
        "SELECT page_number, text_content FROM page_text "
        "WHERE doc_id = 'doc-1' ORDER BY page_number"
    )
    assert rows == [(0, "p0"), (1, "p1")]

    writer.remove_document("doc-1")
    assert db.execute("SELECT count(*) FROM page_text")[0][0] == 0
