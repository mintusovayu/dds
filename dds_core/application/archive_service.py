"""Lazy archive listing/extraction for PDF+native archive pairs.

The service never trusts archive metadata blindly and never loads a whole
archive or entry into memory.  All decompression is bounded by entry count,
declared/actual uncompressed size, compression ratio and a hard byte limit.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ARCHIVE_EXTENSIONS = frozenset({".zip", ".7z", ".rar"})
_MAX_ENTRIES = 500
_MAX_UNCOMPRESSED = 200 * 1024 * 1024
_MAX_DWG = 64 * 1024 * 1024
_MAX_RATIO = 100
_MAX_LIST_BYTES = 2 * 1024 * 1024
_CACHE_MAX_BYTES = 512 * 1024 * 1024
_CACHE_TTL_SECONDS = 7 * 24 * 60 * 60
_CHUNK = 1024 * 1024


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
    value = str(name).replace("\\", "/")
    if not value or "\x00" in value:
        raise ArchiveError("unsafe archive entry")
    if value.startswith("//") or re.match(r"^[A-Za-z]:", value):
        raise ArchiveError("unsafe archive entry")
    pure = PurePosixPath(value)
    if pure.is_absolute():
        raise ArchiveError("unsafe archive entry")
    parts = [part for part in pure.parts if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise ArchiveError("unsafe archive entry")
    if any(len(part) > 255 for part in parts):
        raise ArchiveError("unsafe archive entry")
    return "/".join(parts)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _bounded_command(
    command: list[str],
    *,
    timeout: float,
    max_output: int,
) -> bytes:
    """Run a fixed external tool with a hard output/time limit."""
    proc = subprocess.Popen(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    chunks: list[bytes] = []
    total = 0
    try:
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > max_output:
                proc.kill()
                raise ArchiveError("archive listing is too large")
            chunks.append(chunk)
        try:
            returncode = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            raise ArchiveError("archive tool timed out") from exc
        if returncode not in (0, 1):
            raise ArchiveError("archive cannot be opened")
        return b"".join(chunks)
    finally:
        timer.cancel()
        proc.stdout.close() if proc.stdout is not None else None
        if proc.poll() is None:
            proc.kill()


class ArchiveService:
    """List and extract entries with bounded memory, size and cache usage."""

    def __init__(
        self,
        cache_directory: str | Path,
        *,
        max_cache_bytes: int = _CACHE_MAX_BYTES,
        cache_ttl_seconds: int = _CACHE_TTL_SECONDS,
    ) -> None:
        self.cache_directory = Path(cache_directory)
        self.cache_root = self.cache_directory / "archives"
        self._max_cache_bytes = max(0, int(max_cache_bytes))
        self._cache_ttl = max(0, int(cache_ttl_seconds))

    def _zip_entries(self, path: Path) -> Iterable[ArchiveEntry]:
        try:
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
        except (OSError, zipfile.BadZipFile) as exc:
            raise ArchiveError("archive cannot be opened") from exc
        if len(infos) > _MAX_ENTRIES:
            raise ArchiveError("archive has too many entries")
        total = 0
        compressed_total = 0
        for info in infos:
            if info.is_dir():
                continue
            if info.flag_bits & 0x1:
                raise ArchiveError("encrypted archive is not supported")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ArchiveError("archive contains a symlink")
            name = _safe_name(info.filename)
            size = max(0, int(info.file_size))
            compressed = max(0, int(info.compress_size))
            if size > _MAX_DWG:
                raise ArchiveError("archive entry is too large")
            if size and size > max(1, compressed) * _MAX_RATIO:
                raise ArchiveError("archive compression ratio is too large")
            total += size
            compressed_total += compressed
            if total > _MAX_UNCOMPRESSED:
                raise ArchiveError("archive is too large")
            yield ArchiveEntry(name, size, _kind(name))
        if compressed_total and total > compressed_total * _MAX_RATIO:
            raise ArchiveError("archive compression ratio is too large")

    def _external_text(self, archive: Path, tool: str) -> str:
        executable = shutil.which(tool)
        if executable is None:
            raise ArchiveError(f"{tool} extraction is not installed")
        command = (
            [executable, "l", "-slt", "-ba", "--", str(archive)]
            if tool == "7z"
            else [executable, "lb", str(archive)]
        )
        data = _bounded_command(
            command,
            timeout=30,
            max_output=_MAX_LIST_BYTES,
        )
        return data.decode("utf-8", errors="replace")

    def _external_entries(self, archive: Path, tool: str) -> list[ArchiveEntry]:
        text = self._external_text(archive, tool)
        entries: list[ArchiveEntry] = []
        if tool == "7z":
            current: dict[str, str] = {}
            for line in [*text.splitlines(), ""]:
                if not line.strip():
                    name = current.get("Path")
                    if name and current.get("Attributes", "").find("D") < 0:
                        safe = _safe_name(name)
                        size = int(current.get("Size", "0") or 0)
                        if size > _MAX_DWG:
                            raise ArchiveError("archive entry is too large")
                        entries.append(ArchiveEntry(safe, size, _kind(safe)))
                    current = {}
                elif " = " in line:
                    key, value = line.split(" = ", 1)
                    current[key] = value
        else:
            # unrar lb does not expose sizes; extraction itself is bounded.
            for line in text.splitlines():
                name = line.strip()
                if name:
                    entries.append(ArchiveEntry(_safe_name(name), 0, _kind(name)))
        if len(entries) > _MAX_ENTRIES:
            raise ArchiveError("archive has too many entries")
        total = sum(entry.size for entry in entries)
        if total > _MAX_UNCOMPRESSED:
            raise ArchiveError("archive is too large")
        return entries

    def entries(self, path: str | Path) -> list[ArchiveEntry]:
        self._cleanup_cache()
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

    def _cache_path(self, archive_hash: str, entry_path: str, suffix: str) -> Path:
        entry_hash = hashlib.sha256(entry_path.encode("utf-8")).hexdigest()[:32]
        safe_suffix = suffix if re.fullmatch(r"\.[a-z0-9]{1,10}", suffix) else ".bin"
        return self.cache_root / archive_hash / f"{entry_hash}{safe_suffix}"

    def _cleanup_cache(self) -> None:
        if self._max_cache_bytes <= 0 and self._cache_ttl <= 0:
            return
        now = time.time()
        files: list[tuple[float, int, Path]] = []
        total = 0
        for path in self.cache_root.rglob("*"):
            if not path.is_file() or path.name.endswith(".tmp") or path.name.startswith("."):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if self._cache_ttl and now - stat.st_mtime > self._cache_ttl:
                path.unlink(missing_ok=True)
                continue
            files.append((stat.st_mtime, stat.st_size, path))
            total += stat.st_size
        if self._max_cache_bytes <= 0:
            return
        for _mtime, size, path in sorted(files):
            if total <= self._max_cache_bytes:
                break
            try:
                path.unlink()
                total -= size
            except OSError:
                pass

    def _zip_extract(self, archive: Path, entry_path: str, temporary: Path) -> None:
        try:
            with zipfile.ZipFile(archive) as source:
                info = source.getinfo(entry_path)
                if info.flag_bits & 0x1:
                    raise ArchiveError("encrypted archive is not supported")
                if info.file_size > _MAX_DWG:
                    raise ArchiveError("archive entry is too large")
                with source.open(info, "r") as stream, temporary.open("wb") as target:
                    total = 0
                    while True:
                        chunk = stream.read(_CHUNK)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > _MAX_DWG:
                            raise ArchiveError("archive entry is too large")
                        target.write(chunk)
        except KeyError as exc:
            raise ArchiveError("archive entry not found") from exc
        except ArchiveError:
            raise
        except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
            raise ArchiveError("archive cannot be read") from exc

    def _external_extract(self, archive: Path, entry_path: str, tool: str, temporary: Path) -> None:
        executable = shutil.which(tool)
        if executable is None:
            raise ArchiveError("archive extractor is not installed")
        command = (
            [executable, "x", "-so", "--", str(archive), entry_path]
            if tool == "7z"
            else [executable, "p", "-inul", str(archive), entry_path]
        )
        proc = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        timer = threading.Timer(60, proc.kill)
        timer.start()
        total = 0
        try:
            assert proc.stdout is not None
            with temporary.open("wb") as target:
                while True:
                    chunk = proc.stdout.read(_CHUNK)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > _MAX_DWG:
                        proc.kill()
                        raise ArchiveError("archive entry is too large")
                    target.write(chunk)
            try:
                returncode = proc.wait(timeout=60)
            except subprocess.TimeoutExpired as exc:
                proc.kill()
                raise ArchiveError("archive extraction timed out") from exc
            if returncode != 0:
                raise ArchiveError("archive entry cannot be extracted")
        finally:
            timer.cancel()
            if proc.stdout is not None:
                proc.stdout.close()
            if proc.poll() is None:
                proc.kill()

    def extract(self, path: str | Path, entry_path: str) -> Path:
        archive = Path(path)
        suffix = archive.suffix.lower()
        if suffix not in ARCHIVE_EXTENSIONS:
            raise ArchiveError("not an archive")
        safe_entry = _safe_name(entry_path)
        try:
            archive_hash = _sha256_file(archive)
        except OSError as exc:
            raise ArchiveError("archive cannot be read") from exc
        destination = self._cache_path(archive_hash, safe_entry, Path(safe_entry).suffix.lower())
        now = time.time()
        if destination.is_file():
            try:
                if not self._cache_ttl or now - destination.stat().st_mtime <= self._cache_ttl:
                    destination.touch()
                    return destination
            except OSError:
                pass
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix=".archive-", suffix=".tmp", dir=destination.parent
        )
        os.close(fd)
        temporary = Path(temporary_name)
        try:
            if suffix == ".zip":
                self._zip_extract(archive, safe_entry, temporary)
            else:
                self._external_extract(
                    archive,
                    safe_entry,
                    "7z" if suffix == ".7z" else "unrar",
                    temporary,
                )
            temporary.replace(destination)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        self._cleanup_cache()
        return destination
