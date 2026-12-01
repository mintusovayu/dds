"""Очистка документов, чьи файлы исчезли из каталога."""

from __future__ import annotations

from dds_core.application.indexer import TextIndexer
from dds_core.domain.models import DocumentMetadata


class _Repo:
    def __init__(self, rows: dict[str, DocumentMetadata]) -> None:
        self._rows = rows

    def load_all(self) -> dict[str, DocumentMetadata]:
        return self._rows


class _Writer:
    def __init__(self) -> None:
        self.removed: list[str] = []

    def remove_document(self, doc_id: str) -> None:
        self.removed.append(doc_id)


def _meta(doc_id: str) -> DocumentMetadata:
    return DocumentMetadata(doc_id=doc_id, file_hash=f"h-{doc_id}", cached_size=1, cached_mtime="t")


def test_removes_only_missing_paths() -> None:
    repo = _Repo({"a.pdf": _meta("a"), "b.pdf": _meta("b")})
    writer = _Writer()
    indexer = TextIndexer(None, writer, repo)  # type: ignore[arg-type]

    removed, skipped = indexer.remove_missing_documents({"a.pdf"})

    assert (removed, skipped) == (1, 0)
    assert writer.removed == ["b"]


def test_empty_scan_never_deletes() -> None:
    repo = _Repo({"a.pdf": _meta("a")})
    writer = _Writer()
    indexer = TextIndexer(None, writer, repo)  # type: ignore[arg-type]

    removed, skipped = indexer.remove_missing_documents(set())

    assert (removed, skipped) == (0, 1)
    assert writer.removed == []


def test_large_missing_ratio_is_rejected() -> None:
    repo = _Repo({f"{i}.pdf": _meta(str(i)) for i in range(10)})
    writer = _Writer()
    indexer = TextIndexer(None, writer, repo)  # type: ignore[arg-type]

    removed, skipped = indexer.remove_missing_documents({"0.pdf"})

    assert (removed, skipped) == (0, 9)
    assert writer.removed == []
