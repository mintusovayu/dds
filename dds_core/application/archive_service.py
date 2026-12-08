"""Lazy archive listing/extraction for PDF+native archive pairs."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

ARCHIVE_EXTENSIONS = frozenset({".zip", ".7z", ".rar"})
_MAX_ENTRIES = 500
_MAX_UNCOMPRESSED = 200 * 1024 * 1024
_MAX_DWG = 64 * 1024 * 1024


class ArchiveError(RuntimeError):
    """The archive cannot be read or is unsafe."""


@dataclass(frozen=True)
class ArchiveEntry:
    path: str
    size: int
    kind: str

    def as_dict(self) -> dict[str, object]:
        return {"path": self.path, "size": self.size, "kind": self.kind}


def is_archive(path: str | Path) -> bool:
    return Path(path).suffix.lower() in ARCHIVE_EXTENSIONS


def _kind(path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix == ".dwg":
        return "dwg"
    if suffix == ".pdf":
        return "pdf"
    return "file"


def _safe_name(name: str) -> str:
    value = name.replace("\\", "/").lstrip("/")
    if not value or value.startswith("../") or "/../" in value or value == "..":
        raise ArchiveError("unsafe archive entry")
    return value


class ArchiveService:
    """List and extract entries without persisting archive metadata."""

    def __init__(self, cache_directory: str | Path) -> None:
        self.cache_directory = Path(cache_directory)

    def _zip_entries(self, path: Path) -> Iterable[ArchiveEntry]:
        try:
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
        except (OSError, zipfile.BadZipFile) as exc:
            raise ArchiveError("archive cannot be opened") from exc
        if len(infos) > _MAX_ENTRIES:
            raise ArchiveError("archive has too many entries")
        total = 0
        for info in infos:
            if info.is_dir():
                continue
            name = _safe_name(info.filename)
            total += max(0, info.file_size)
            if total > _MAX_UNCOMPRESSED:
                raise ArchiveError("archive is too large")
            yield ArchiveEntry(name, int(info.file_size), _kind(name))

    def _external_entries(self, archive: Path, tool: str) -> list[ArchiveEntry]:
        executable = shutil.which(tool)
        if executable is None:
            raise ArchiveError(f"{tool} extraction is not installed")
        if tool == "7z":
            command = [executable, "l", "-slt", "-ba", "--", str(archive)]
        else:
            command = [executable, "lb", str(archive)]
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, timeout=30, check=False
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ArchiveError("archive cannot be opened") from exc
        if result.returncode not in (0, 1):
            raise ArchiveError("archive cannot be opened")
        entries: list[ArchiveEntry] = []
        if tool == "7z":
            current: dict[str, str] = {}
            for line in [*result.stdout.splitlines(), ""]:
                if not line.strip():
                    name = current.get("Path")
                    if name and current.get("Attributes", "").find("D") < 0:
                        safe = _safe_name(name)
                        entries.append(
                            ArchiveEntry(safe, int(current.get("Size", "0") or 0), _kind(safe))
                        )
                    current = {}
                elif " = " in line:
                    key, value = line.split(" = ", 1)
                    current[key] = value
        else:
            for line in result.stdout.splitlines():
                name = line.strip()
                if name:
                    safe = _safe_name(name)
                    entries.append(ArchiveEntry(safe, 0, _kind(safe)))
        if len(entries) > _MAX_ENTRIES:
            raise ArchiveError("archive has too many entries")
        total = sum(entry.size for entry in entries)
        if total > _MAX_UNCOMPRESSED:
            raise ArchiveError("archive is too large")
        return entries

    def entries(self, path: str | Path) -> list[ArchiveEntry]:
        archive = Path(path)
        suffix = archive.suffix.lower()
        if suffix == ".zip":
            return list(self._zip_entries(archive))
        if suffix == ".7z":
            return self._external_entries(archive, "7z")
        if suffix == ".rar":
            return self._external_entries(archive, "unrar")
        raise ArchiveError("not an archive")

    def first_dwg(self, path: str | Path) -> ArchiveEntry | None:
        for entry in self.entries(path):
            if entry.kind == "dwg":
                return entry
        return None

    def extract(self, path: str | Path, entry_path: str) -> Path:
        archive = Path(path)
        suffix = archive.suffix.lower()
        if suffix not in {".zip", ".7z", ".rar"}:
            raise ArchiveError("not an archive")
        entry_path = _safe_name(entry_path)
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()[:32]
        destination = self.cache_directory / digest / Path(entry_path).name
        if destination.is_file():
            return destination
        destination.parent.mkdir(parents=True, exist_ok=True)
        if suffix == ".zip":
            try:
                with zipfile.ZipFile(archive) as source:
                    info = source.getinfo(entry_path)
                    if info.file_size > _MAX_DWG:
                        raise ArchiveError("archive entry is too large")
                    data = source.read(info)
            except KeyError as exc:
                raise ArchiveError("archive entry not found") from exc
            except (OSError, zipfile.BadZipFile) as exc:
                raise ArchiveError("archive cannot be read") from exc
        else:
            executable = shutil.which("7z" if suffix == ".7z" else "unrar")
            if executable is None:
                raise ArchiveError("archive extractor is not installed")
            command = (
                [executable, "x", "-so", "--", str(archive), entry_path]
                if suffix == ".7z"
                else [executable, "p", "-inul", str(archive), entry_path]
            )
            try:
                result = subprocess.run(command, capture_output=True, timeout=60, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ArchiveError("archive cannot be read") from exc
            if result.returncode != 0 or len(result.stdout) > _MAX_DWG:
                raise ArchiveError("archive entry cannot be extracted")
            data = result.stdout
        temporary = destination.with_suffix(destination.suffix + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(destination)
        return destination
