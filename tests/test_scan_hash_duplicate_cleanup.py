"""Duplicate-content reindex must remove the stale path row."""

from __future__ import annotations

from dds_core.application.scan.scan_hash import FileHashService
from dds_core.domain.models import HashOutcome


class _Scanner:
    def get_file_info(self, _path):
        return {"file_size": 20, "last_modified": "new"}

    def get_relative_path(self, _path, _root):
        return "TDM/doc.pdf"


class _Hasher:
    def compute_hash_with_bytes(self, _path, _limit):
        return "same-hash", b"x" * 20


class _Cache:
    def get_by_path(self, _path):
        return ("stale-doc", "old-hash", 10, "old")

    def get_doc_id_by_hash(self, _hash):
        return "other-doc"

    def register_hash(self, _hash, _doc_id):
        pass


class _Indexer:
    def __init__(self):
        self.removed: list[str] = []

    def remove_document(self, doc_id):
        self.removed.append(doc_id)


def test_duplicate_content_removes_old_document_row() -> None:
    indexer = _Indexer()
    service = FileHashService(_Scanner(), _Hasher(), _Cache(), indexer)  # type: ignore[arg-type]
    result = service.hash_file("/tmp/doc.pdf", "/tmp")
    assert result.outcome == HashOutcome.DUPLICATE
    assert indexer.removed == ["stale-doc"]
