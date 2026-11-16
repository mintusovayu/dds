"""Тесты полной перестройки identifier-индекса."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.domain.index_plan import DocumentIndexPlan, PageRecord
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_identifier_indexer import (
    SqliteIdentifierIndexer,
)
from dds_core.infrastructure.sqlite_identifier_repository import (
    SqliteIdentifierRepository,
)
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter


@pytest.fixture
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    adapter = SQLiteAdapter(str(tmp_path / "indexer.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


def test_rebuild_populates_index_and_search(db: SQLiteAdapter) -> None:
    """Rebuild из page_text заполняет таблицу и trigram-поиск."""
    SqliteIndexWriter(db).write_plan(
        DocumentIndexPlan(
            doc_id="d1",
            file_path="a.pdf",
            file_hash="h1",
            file_size=1,
            last_modified="2026-01-01T00:00:00+00:00",
            page_count=1,
            indexed_at="2026-01-01T00:00:00+00:00",
            pages=(PageRecord(0, "код 3600MCC1012-РЗА", "код"),),
        )
    )

    total = SqliteIdentifierIndexer(db).rebuild()

    assert total == 1
    assert db.execute("SELECT count(*) FROM identifier_fts")[0][0] == 1
    hits = SqliteIdentifierRepository(db).search("3600MCC1012-P3A")
    assert hits and hits[0].doc_id == "d1"
