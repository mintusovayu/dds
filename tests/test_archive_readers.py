"""Bounded ZIP/7z/RAR archive reader coverage."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from dds_core.infrastructure import archive_readers
from dds_core.infrastructure.archive_policy import ArchiveError


def _zip(path: Path, files: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("dir/", b"")
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def test_zip_entries_and_extract(tmp_path: Path) -> None:
    archive = _zip(tmp_path / "a.zip", {"dir/a.dwg": b"dwg", "b.txt": b"text"})
    reader = archive_readers.ZipArchiveReader()
    entries = reader.entries(archive)
    assert [entry.path for entry in entries] == ["dir/a.dwg", "b.txt"]
    out = tmp_path / "out.bin"
    reader.extract(archive, "dir/a.dwg", out)
    assert out.read_bytes() == b"dwg"


def test_zip_rejects_bad_archive_and_symlink(tmp_path: Path) -> None:
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not-zip")
    with pytest.raises(ArchiveError):
        archive_readers.ZipArchiveReader().entries(bad)

    link = tmp_path / "link.zip"
    with zipfile.ZipFile(link, "w") as archive:
        info = zipfile.ZipInfo("link")
        info.external_attr = 0o120777 << 16
        archive.writestr(info, b"")
    with pytest.raises(ArchiveError, match="symlink"):
        archive_readers.ZipArchiveReader().entries(link)


def test_zip_entry_limits_and_missing(tmp_path: Path, monkeypatch) -> None:
    archive = _zip(tmp_path / "a.zip", {"a.txt": b"1234"})
    monkeypatch.setattr(archive_readers, "_MAX_DWG", 1)
    with pytest.raises(ArchiveError, match="too large"):
        archive_readers.ZipArchiveReader().entries(archive)
    monkeypatch.setattr(archive_readers, "_MAX_DWG", 1024)
    with pytest.raises(ArchiveError, match="not found"):
        archive_readers.ZipArchiveReader().extract(archive, "missing", tmp_path / "x")


def test_external_reader_requires_tool(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(archive_readers.shutil, "which", lambda _tool: None)
    reader = archive_readers.ExternalArchiveReader("7z", ".7z")
    with pytest.raises(ArchiveError, match="not installed"):
        reader.entries(tmp_path / "a.7z")
    with pytest.raises(ArchiveError, match="not installed"):
        reader.extract(tmp_path / "a.7z", "x", tmp_path / "out")


def test_external_7z_entries_are_parsed(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(archive_readers.shutil, "which", lambda _tool: "/usr/bin/7z")
    monkeypatch.setattr(
        archive_readers,
        "_bounded_command",
        lambda *_args, **_kw: b"Path = a.dwg\nSize = 4\nAttributes = A\n\n"
        b"Path = dir\nSize = 0\nAttributes = D\n\n",
    )
    entries = archive_readers.ExternalArchiveReader("7z", ".7z").entries(tmp_path / "a.7z")
    assert [(entry.path, entry.size) for entry in entries] == [("a.dwg", 4)]
