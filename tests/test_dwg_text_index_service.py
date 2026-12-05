"""DwgTextIndexService contract tests."""

from __future__ import annotations

import pytest
from dds_core.application.dwg_text_index_service import DwgTextIndexService
from dds_core.domain.dwg_text import correlate_text_units
from tests.dwg.helpers import make_artifact


class FakeRepository:
    def __init__(self) -> None:
        self.replacements = []
        self.queries = []

    def replace_document(self, doc_id, artifact, correlation) -> None:
        self.replacements.append((doc_id, artifact, correlation))

    def search(self, query, limit=20):
        self.queries.append((query, limit))
        return [{"doc_id": "doc-1"}]


def test_index_validates_doc_and_artifact_identity() -> None:
    repository = FakeRepository()
    service = DwgTextIndexService(repository)
    artifact = make_artifact()
    correlation = correlate_text_units(artifact.file.path, artifact.text_units, ("НАСОС",))
    service.index("doc-1", artifact, correlation)
    assert len(repository.replacements) == 1
    with pytest.raises(ValueError):
        service.index("", artifact, correlation)
    other = correlate_text_units("other.dwg", artifact.text_units, ("НАСОС",))
    with pytest.raises(ValueError):
        service.index("doc-1", artifact, other)


def test_search_delegates_and_validates_limit() -> None:
    repository = FakeRepository()
    service = DwgTextIndexService(repository)
    assert service.search("насос") == [{"doc_id": "doc-1"}]
    assert repository.queries == [("насос", 20)]
    with pytest.raises(ValueError):
        service.search("x", 0)
