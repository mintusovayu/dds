"""Тесты репозитория идентификаторов."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.domain.index_plan import DocumentIndexPlan, PageRecord
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_identifier_repository import (
    SqliteIdentifierRepository,
)
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter


@pytest.fixture
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    adapter = SQLiteAdapter(str(tmp_path / "ident.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


def _seed(db: SQLiteAdapter) -> None:
    writer = SqliteIndexWriter(db)
    writer.write_plan(
        DocumentIndexPlan(
            doc_id="d1",
            file_path="a.pdf",
            file_hash="h1",
            file_size=1,
            last_modified="2026-01-01T00:00:00+00:00",
            page_count=1,
            indexed_at="2026-01-01T00:00:00+00:00",
            pages=(PageRecord(0, "text", "text"),),
        )
    )
    db.execute_write(
        "INSERT INTO document_identifiers "
        "(doc_id, page_number, start_offset, end_offset, original, skeleton, features) "
        "VALUES ('d1', 0, 0, 18, '3600MCC1012-РЗА', '3600mcc1012-p3a', 'digit')"
    )
    db.execute_write(
        "INSERT INTO identifier_fts(rowid, skeleton, identifier_id, doc_id, page_number) "
        "SELECT identifier_id, skeleton, identifier_id, doc_id, page_number "
        "FROM document_identifiers"
    )


def test_search_exact_skeleton(db: SQLiteAdapter) -> None:
    _seed(db)
    repo = SqliteIdentifierRepository(db)
    hits = repo.search("3600MCC1012-P3A")
    assert len(hits) == 1
    assert hits[0].doc_id == "d1"
    assert hits[0].original == "3600MCC1012-РЗА"


def test_search_fallback_trigram(db: SQLiteAdapter) -> None:
    _seed(db)
    repo = SqliteIdentifierRepository(db)
    hits = repo.search("MCC1012")
    assert len(hits) == 1
    assert hits[0].page_number == 0


def test_search_fuzzy_typo(db: SQLiteAdapter) -> None:
    """Опечатка (удаление символа) находит исходный тег."""
    _seed(db)
    repo = SqliteIdentifierRepository(db)
    hits = repo.search("3600MCC1012-P3")
    assert hits
    assert hits[0].original == "3600MCC1012-РЗА"
