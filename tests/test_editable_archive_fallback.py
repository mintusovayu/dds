"""Regression: archive fallback must not unpack a 1-column row as NativeFileRecord."""

from __future__ import annotations

import asyncio
import zipfile
from pathlib import Path
from types import SimpleNamespace

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_editable_file_repository import (
    SqliteEditableFileRepository,
)
from dds_web.routers.document_preview import document_editable_archive_tree


def test_archive_for_doc_returns_path_and_endpoint_uses_it(tmp_path: Path) -> None:
    adapter = SQLiteAdapter(str(tmp_path / "archive.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES ('d','a.pdf','h',1,1,'','')"
        )
        archive = tmp_path / "a.zip"
        with zipfile.ZipFile(archive, "w") as source:
            source.writestr("doc.txt", "x")
        (tmp_path / "a.pdf").write_bytes(b"pdf")
        repository = SqliteEditableFileRepository(adapter)
        repository.replace_all(
            [
                ("d", "a.pdf", ".pdf", "primary_native", "", 1, 1, "exact", 1.0, "t"),
                ("d", "a.zip", ".zip", "archive", "", 0, 1, "exact", 1.0, "t"),
            ]
        )
        assert repository.archive_for_doc("d").file_path == "a.zip"
        deps = SimpleNamespace(
            rd_directory=str(tmp_path),
            editable_file_repository=repository,
            native_file_repository=None,
            preview_executor=None,
            api_executor=None,
        )
        payload = asyncio.run(document_editable_archive_tree("d", deps=deps))
        assert payload["available"] is True
        assert payload["entries"][0]["path"] == "doc.txt"
    finally:
        adapter.close()
