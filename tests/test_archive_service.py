"""ArchiveService: lazy list/extract without archive metadata in DB."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from dds_core.infrastructure.archive_service import ArchiveError, ArchiveService


def _zip(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("01.dwg", b"DWG")
        archive.writestr("02.pdf", b"PDF")
    return path


def test_lists_entries_and_finds_first_dwg(tmp_path: Path) -> None:
    path = _zip(tmp_path / "set.zip")
    service = ArchiveService(tmp_path / "cache")
    entries = service.entries(path)
    assert [entry.path for entry in entries][:2] == ["01.dwg", "02.pdf"]
    assert entries[0].kind == "dwg"
    assert service.first_dwg(path).path == "01.dwg"
    extracted = service.extract(path, "01.dwg")
    assert extracted.read_bytes() == b"DWG"
    assert service.extract(path, "01.dwg") == extracted


def test_rejects_path_traversal(tmp_path: Path) -> None:
    path = _zip(tmp_path / "set.zip")
    service = ArchiveService(tmp_path / "cache")
    with pytest.raises(ArchiveError):
        service.extract(path, "../escape.dwg")


def test_non_archive_is_empty(tmp_path: Path) -> None:
    path = tmp_path / "x.dwg"
    path.write_bytes(b"DWG")
    with pytest.raises(ArchiveError):
        ArchiveService(tmp_path / "cache").entries(path)


def test_archive_tree_route_lists_entries(tmp_path: Path) -> None:
    import asyncio
    from types import SimpleNamespace

    from dds_web.routers.documents import document_editable_archive_tree

    archive = tmp_path / "set.zip"
    with zipfile.ZipFile(archive, "w") as source:
        source.writestr("01.dwg", b"DWG")
        source.writestr("readme.txt", b"ok")
    repository = SimpleNamespace(for_doc=lambda _doc_id: ("doc", archive.name))
    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        native_file_repository=repository,
        editable_file_repository=None,
        preview_executor=None,
        api_executor=None,
    )
    payload = asyncio.run(document_editable_archive_tree("doc", deps=deps))
    assert payload["available"] is True
    assert payload["count"] == 2
    assert payload["entries"][0]["kind"] == "dwg"


def _zip_with(path: Path, name: str, data: bytes) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, data)
    return path


def test_rejects_zip_bomb_ratio(tmp_path: Path) -> None:
    path = _zip_with(tmp_path / "bomb.zip", "zeros.dwg", b"\0" * (2 * 1024 * 1024))
    with pytest.raises(ArchiveError, match="ratio"):
        ArchiveService(tmp_path / "cache").entries(path)


def test_rejects_too_many_entries(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("dds_core.infrastructure.archive_readers._MAX_ENTRIES", 2)
    path = tmp_path / "many.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for index in range(3):
            archive.writestr(f"{index}.pdf", b"x")
    with pytest.raises(ArchiveError, match="too many"):
        ArchiveService(tmp_path / "cache").entries(path)


@pytest.mark.parametrize("name", ["../evil.pdf", "C:\\evil.pdf", "/evil.pdf", "\\\\server\\x.pdf"])
def test_rejects_unsafe_names(tmp_path: Path, name: str) -> None:
    path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(name, b"x")
    with pytest.raises(ArchiveError):
        ArchiveService(tmp_path / "cache").entries(path)


def test_extract_cache_is_bounded(tmp_path: Path) -> None:
    path = tmp_path / "set.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.dwg", b"a" * 100)
        archive.writestr("b.dwg", b"b" * 100)
    cache = tmp_path / "cache"
    service = ArchiveService(cache, max_cache_bytes=150)
    first = service.extract(path, "a.dwg")
    second = service.extract(path, "b.dwg")
    assert first != second
    assert second.is_file()
    total = sum(item.stat().st_size for item in (cache / "archives").rglob("*") if item.is_file())
    assert total <= 150


def test_archive_entry_download_route(tmp_path: Path) -> None:
    import asyncio
    from types import SimpleNamespace

    from dds_web.routers.document_preview import editable_archive_entry_download

    archive = tmp_path / "set.zip"
    with zipfile.ZipFile(archive, "w") as source:
        source.writestr("readme.txt", b"ok")
    repo = SimpleNamespace(list_for_doc=lambda _doc_id: [{"id": 7, "file_path": archive.name}])
    deps = SimpleNamespace(rd_directory=str(tmp_path), editable_file_repository=repo)
    response = asyncio.run(editable_archive_entry_download("doc", 7, path="readme.txt", deps=deps))
    assert Path(response.path).read_bytes() == b"ok"
    assert response.filename == "readme.txt"


def test_zip_reader_is_independent_adapter(tmp_path: Path) -> None:
    from dds_core.infrastructure.archive_readers import ZipArchiveReader

    path = tmp_path / "reader.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("drawing.dwg", b"DWG")
    reader = ZipArchiveReader()
    entries = reader.entries(path)
    assert entries[0].path == "drawing.dwg"
    target = tmp_path / "out.dwg"
    reader.extract(path, "drawing.dwg", target)
    assert target.read_bytes() == b"DWG"
