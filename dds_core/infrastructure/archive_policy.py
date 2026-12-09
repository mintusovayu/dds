"""Archive safety policy shared by readers and service."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

ARCHIVE_EXTENSIONS = frozenset({".zip", ".7z", ".rar"})
MAX_ENTRIES = 500
MAX_UNCOMPRESSED = 200 * 1024 * 1024
MAX_DWG = 64 * 1024 * 1024
MAX_RATIO = 100
MAX_LIST_BYTES = 2 * 1024 * 1024
CACHE_MAX_BYTES = 512 * 1024 * 1024
CACHE_TTL_SECONDS = 7 * 24 * 60 * 60
CHUNK = 1024 * 1024


class ArchiveError(RuntimeError):
    """The archive cannot be read or is unsafe."""


def safe_name(name: str) -> str:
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
