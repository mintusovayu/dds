"""Regression guard for the native/editable compatibility split."""

from __future__ import annotations

from pathlib import Path

from dds_core.application.documents.editable_file_service import EditableFileService
from dds_core.domain.models import DocumentMetadata
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.file_scanner import DirectoryScanner
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_editable_file_repository import (
    SqliteEditableFileRepository,
)
from dds_core.infrastructure.sqlite_native_file_repository import (
    SqliteNativeFileRepository,
)


class _Docs:
    def __init__(self, rows: dict[str, DocumentMetadata]) -> None:
        self._rows = rows

    def load_all(self) -> dict[str, DocumentMetadata]:
        return self._rows


def _meta(doc_id: str) -> DocumentMetadata:
    return DocumentMetadata(doc_id=doc_id, file_hash="h", cached_size=1, cached_mtime="t")


def test_native_and_editable_views_agree_after_rebuild(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0.pdf").write_bytes(b"pdf")
    (tmp_path / "docs" / "1800-1410-214-DTL-001-0_NATIVE.docx").write_bytes(b"docx")
    adapter = SQLiteAdapter(str(tmp_path / "parity.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES ('d','docs/1800-1410-214-DTL-001-0.pdf','h',1,1,'','')"
        )
        native = SqliteNativeFileRepository(adapter)
        editable = SqliteEditableFileRepository(adapter)
        service = EditableFileService(
            DirectoryScanner(),
            _Docs({"docs/1800-1410-214-DTL-001-0.pdf": _meta("d")}),
            native,
            str(tmp_path),
            editable_repository=editable,
        )
        service.rebuild()
        native_row = native.for_doc("d")
        editable_row = editable.primary_for_doc("d")
        assert native_row is not None
        assert editable_row is not None
        assert native_row[1] == editable_row[1] == "docs/1800-1410-214-DTL-001-0_NATIVE.docx"
    finally:
        adapter.close()
