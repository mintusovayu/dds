"""One-document DWG text indexing orchestration."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_core.application.dwg_text_indexing_service import DwgTextIndexingService
from tests.dwg.helpers import make_artifact


class Extractor:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.calls = 0

    def extract(self, path: str):
        self.calls += 1
        assert path == str(self.path)
        return make_artifact()


class Correlator:
    def correlate_stored(self, artifact, doc_id, stored):
        return ("correlation", doc_id, stored)


class Indexer:
    def __init__(self) -> None:
        self.calls = []

    def index(self, doc_id, artifact, correlation) -> None:
        self.calls.append((doc_id, artifact, correlation))


class NativeRepository:
    def __init__(self, record) -> None:
        self.record = record

    def for_doc(self, doc_id):
        return self.record


def test_index_document_resolves_native_and_persists(tmp_path: Path) -> None:
    native = tmp_path / "native" / "a.dwg"
    native.parent.mkdir()
    native.write_bytes(b"DWG")
    indexer = Indexer()
    service = DwgTextIndexingService(
        Extractor(native), Correlator(), indexer,
        NativeRepository(("doc", "native/a.dwg", ".dwg", 3, "exact", 1.0)),
        object(), str(tmp_path), pending_documents=lambda _limit: ["doc"],
    )
    assert service.index_document("doc") is True
    assert indexer.calls[0][0] == "doc"
    assert service.index_pending(10) == 1


def test_index_document_rejects_escape_and_missing(tmp_path: Path) -> None:
    service = DwgTextIndexingService(
        Extractor(tmp_path / "a.dwg"), Correlator(), Indexer(),
        NativeRepository(("doc", "../escape.dwg", ".dwg", 3, "exact", 1.0)),
        object(), str(tmp_path),
    )
    with pytest.raises(ValueError):
        service.index_document("doc")
    missing = DwgTextIndexingService(
        Extractor(tmp_path / "a.dwg"), Correlator(), Indexer(),
        NativeRepository(("doc", "missing.dwg", ".dwg", 3, "exact", 1.0)),
        object(), str(tmp_path),
    )
    assert missing.index_document("doc") is False
