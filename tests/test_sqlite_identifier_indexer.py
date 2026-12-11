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


def test_rebuild_changed_since_updates_only_new_docs(db: SQLiteAdapter) -> None:
    """Инкрементальный rebuild не трогает неизменённые документы."""
    writer = SqliteIndexWriter(db)
    for doc_id, stamp, tag in (
        ("d1", "2026-01-01T00:00:00+00:00", "AAA-111"),
        ("d2", "2026-01-02T00:00:00+00:00", "BBB-222"),
    ):
        writer.write_plan(
            DocumentIndexPlan(
                doc_id=doc_id,
                file_path=f"{doc_id}.pdf",
                file_hash=f"h-{doc_id}",
                file_size=1,
                last_modified=stamp,
                page_count=1,
                indexed_at=stamp,
                pages=(PageRecord(0, f"код {tag}", "код"),),
            )
        )
    indexer = SqliteIdentifierIndexer(db)
    assert indexer.rebuild() == 2

    writer.write_plan(
        DocumentIndexPlan(
            doc_id="d3",
            file_path="d3.pdf",
            file_hash="h-d3",
            file_size=1,
            last_modified="2026-01-03T00:00:00+00:00",
            page_count=1,
            indexed_at="2026-01-03T00:00:00+00:00",
            pages=(PageRecord(0, "код CCC-333", "код"),),
        )
    )
    added = indexer.rebuild_changed_since("2026-01-02T12:00:00+00:00")
    assert added == 1
    assert db.execute("SELECT count(*) FROM document_identifiers WHERE doc_id='d1'")[0][0] == 1
    assert db.execute("SELECT count(*) FROM document_identifiers WHERE doc_id='d3'")[0][0] == 1


def test_rebuild_batches_writes_per_chunk() -> None:
    from dds_core.infrastructure.sqlite_identifier_indexer import SqliteIdentifierIndexer

    class _DB:
        def __init__(self) -> None:
            self.batches = 0
            self.statements: list[str] = []

        def execute(self, query: str, params=()):
            assert "FROM page_text" in query
            return [
                ("d1", 0, "код AAA-111"),
                ("d2", 0, "код BBB-222"),
            ]

        def execute_write_many(self, queries) -> None:
            self.batches += 1
            self.statements.extend(query for query, _ in queries)

    db = _DB()
    total = SqliteIdentifierIndexer(db)._rebuild_docs(["d1", "d2"])  # type: ignore[arg-type]
    assert total == 2
    assert db.batches == 1
    assert sum("DELETE FROM document_identifiers" in q for q in db.statements) == 1
    assert sum("INSERT INTO identifier_fts" in q for q in db.statements) == 1
