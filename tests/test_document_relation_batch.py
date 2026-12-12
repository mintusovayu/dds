"""Relation rebuild flushes bounded batches instead of buffering the corpus."""

from __future__ import annotations

from dds_core.infrastructure.sqlite_document_relation_repository import (
    _BATCH_FLUSH_SIZE,
    SqliteDocumentRelationRepository,
)


class _Db:
    def __init__(self) -> None:
        self.batches: list[int] = []

    def execute_write_many(self, queries):
        self.batches.append(len(list(queries)))


def test_write_batch_flushes_bounded_chunks() -> None:
    db = _Db()
    repo = SqliteDocumentRelationRepository(db)
    total = _BATCH_FLUSH_SIZE * 2 + 1
    with repo.write_batch():
        for _ in range(total):
            repo._write("INSERT INTO x VALUES (?)", (1,))
    assert db.batches == [_BATCH_FLUSH_SIZE, _BATCH_FLUSH_SIZE, 1]
