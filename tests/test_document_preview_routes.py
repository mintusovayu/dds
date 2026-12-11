"""Additional document-preview route coverage."""

from __future__ import annotations

import asyncio
import zipfile
from pathlib import Path
from types import SimpleNamespace

from dds_core.domain.editable_files import NativeFileRecord
from dds_web.routers.document_preview import (
    document_editable_archive_tree,
    download_native_document,
    editable_archive_entry_download,
)


class _Repo:
    def __init__(self, path: str) -> None:
        self.path = path

    def list_for_doc(self, doc_id: str) -> list[dict]:
        return [
            {
                "id": 5,
                "doc_id": doc_id,
                "file_path": self.path,
                "file_name": Path(self.path).name,
                "extension": Path(self.path).suffix,
                "role": "primary_native",
                "variant": "",
                "is_primary": True,
                "file_size": 1,
                "match_kind": "exact",
                "confidence": 1.0,
                "updated_at": "",
            }
        ]

    def primary_for_doc(self, doc_id: str) -> NativeFileRecord:
        return NativeFileRecord(doc_id, self.path, Path(self.path).suffix, 1, "exact", 1.0)


def _deps(root: Path, repo: _Repo) -> SimpleNamespace:
    return SimpleNamespace(
        rd_directory=str(root),
        editable_file_repository=repo,
        native_file_repository=None,
        preview_executor=None,
        api_executor=None,
    )


def test_download_native_document_primary_and_selected(tmp_path: Path) -> None:
    file = tmp_path / "a.docx"
    file.write_bytes(b"docx")
    deps = _deps(tmp_path, _Repo("a.docx"))
    primary = asyncio.run(download_native_document("doc", deps=deps))
    selected = asyncio.run(download_native_document("doc", file_id=5, deps=deps))
    assert primary.path == selected.path == str(file)


def test_archive_tree_and_entry_download(tmp_path: Path) -> None:
    archive = tmp_path / "a.zip"
    with zipfile.ZipFile(archive, "w") as source:
        source.writestr("a.docx", b"docx")
    deps = _deps(tmp_path, _Repo("a.zip"))
    tree = asyncio.run(document_editable_archive_tree("doc", file_id=5, deps=deps))
    assert tree["available"] is True
    assert tree["entries"][0]["path"] == "a.docx"
    response = asyncio.run(editable_archive_entry_download("doc", 5, "a.docx", deps=deps))
    assert str(response.path).endswith(".docx")
    missing = asyncio.run(
        document_editable_archive_tree("doc", file_id=5, deps=_deps(tmp_path, _Repo("missing.zip")))
    )
    assert missing["available"] is False


def test_archive_entries_wrapper_delegates(monkeypatch) -> None:
    from dds_web.routers import document_preview

    async def fake(_doc_id, file_id, deps):
        _ = (file_id, deps)
        return {"available": True, "count": 0, "entries": []}

    monkeypatch.setattr(document_preview, "document_editable_archive_tree", fake)
    payload = asyncio.run(document_preview.editable_archive_entries("doc", 5, deps=None))
    assert payload["available"] is True
