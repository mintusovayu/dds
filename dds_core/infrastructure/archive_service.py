"""Lazy archive listing/extraction for PDF+native archive pairs.

The service never trusts archive metadata blindly and never loads a whole
archive or entry into memory.  All decompression is bounded by entry count,
declared/actual uncompressed size, compression ratio and a hard byte limit.
"""

from __future__ import annotations

import os
import tempfile
import time
from collections.abc import Iterable
from pathlib import Path

from .archive_cache import ArchiveCache
from .archive_models import ArchiveEntry
from .archive_models import is_archive as is_archive
from .archive_policy import ARCHIVE_EXTENSIONS, CACHE_MAX_BYTES, CACHE_TTL_SECONDS, ArchiveError
from .archive_policy import safe_name as _safe_name
from .archive_readers import ArchiveReader, ExternalArchiveReader, ZipArchiveReader

_CACHE_MAX_BYTES = CACHE_MAX_BYTES
_CACHE_TTL_SECONDS = CACHE_TTL_SECONDS


class ArchiveService:
    """List and extract entries with bounded memory, size and cache usage."""

    def __init__(
        self,
        cache_directory: str | Path,
        *,
        max_cache_bytes: int = _CACHE_MAX_BYTES,
        cache_ttl_seconds: int = _CACHE_TTL_SECONDS,
        readers: Iterable[ArchiveReader] | None = None,
    ) -> None:
        self.cache_directory = Path(cache_directory)
        self._cache = ArchiveCache(
            self.cache_directory / "archives",
            max_bytes=max_cache_bytes,
            ttl_seconds=cache_ttl_seconds,
        )
        self.cache_root = self._cache.root
        self._readers = {
            suffix: reader
            for reader in (
                readers
                if readers is not None
                else (
                    ZipArchiveReader(),
                    ExternalArchiveReader("7z", ".7z"),
                    ExternalArchiveReader("unrar", ".rar"),
                )
            )
            for suffix in reader.suffixes
        }

    def entries(self, path: str | Path) -> list[ArchiveEntry]:
        self._cache.cleanup()
        archive = Path(path)
        reader = self._readers.get(archive.suffix.lower())
        if reader is None:
            raise ArchiveError("not an archive")
        return reader.entries(archive)

    def first_dwg(self, path: str | Path) -> ArchiveEntry | None:
        for entry in self.entries(path):
            if entry.kind == "dwg":
                return entry
        return None

    def extract(self, path: str | Path, entry_path: str) -> Path:
        archive = Path(path)
        suffix = archive.suffix.lower()
        if suffix not in ARCHIVE_EXTENSIONS:
            raise ArchiveError("not an archive")
        safe_entry = _safe_name(entry_path)
        try:
            archive_hash = self._cache.hash_file(archive)
        except OSError as exc:
            raise ArchiveError("archive cannot be read") from exc
        destination = self._cache.path(archive_hash, safe_entry, Path(safe_entry).suffix.lower())
        now = time.time()
        if destination.is_file():
            try:
                if not self._cache.ttl or now - destination.stat().st_mtime <= self._cache.ttl:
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
            reader = self._readers.get(suffix)
            if reader is None:
                raise ArchiveError("not an archive")
            reader.extract(archive, safe_entry, temporary)
            temporary.replace(destination)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
        self._cache.cleanup()
        return destination
