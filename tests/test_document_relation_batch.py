"""Relation rebuild flushes bounded batches instead of buffering the corpus."""

from __future__ import annotations

from dds_core.infrastructure.sqlite_document_relation_repository import (
    SqliteDocumentRelationRepository,
)


class _Db:
    def __init__(self) -> None:
        self.batches: list[int] = []

    def execute_write_many(self, queries):
        self.batches.append(len(list(queries)))


def test_write_batch_is_one_transaction() -> None:
    db = _Db()
    repo = SqliteDocumentRelationRepository(db)
    with repo.write_batch():
        for _ in range(1001):
            repo._write("INSERT INTO x VALUES (?)", (1,))
    assert db.batches == [1001]
