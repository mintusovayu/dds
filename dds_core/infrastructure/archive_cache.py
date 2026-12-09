"""Content-addressed archive cache with TTL/LRU enforcement."""

from __future__ import annotations

import hashlib
import re
import time
from pathlib import Path

from .archive_policy import CACHE_MAX_BYTES, CACHE_TTL_SECONDS, CHUNK


class ArchiveCache:
    def __init__(
        self,
        root: str | Path,
        *,
        max_bytes: int = CACHE_MAX_BYTES,
        ttl_seconds: int = CACHE_TTL_SECONDS,
    ) -> None:
        self.root = Path(root)
        self.max_bytes = max(0, int(max_bytes))
        self.ttl = max(0, int(ttl_seconds))

    def hash_file(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while True:
                chunk = stream.read(CHUNK)
                if not chunk:
                    break
                digest.update(chunk)
        return digest.hexdigest()

    def path(self, archive_hash: str, entry_path: str, suffix: str) -> Path:
        entry_hash = hashlib.sha256(entry_path.encode("utf-8")).hexdigest()[:32]
        safe_suffix = suffix if re.fullmatch(r"\.[a-z0-9]{1,10}", suffix) else ".bin"
        return self.root / archive_hash / f"{entry_hash}{safe_suffix}"

    def cleanup(self) -> None:
        if self.max_bytes <= 0 and self.ttl <= 0:
            return
        now = time.time()
        files: list[tuple[float, int, Path]] = []
        total = 0
        for path in self.root.rglob("*"):
            if not path.is_file() or path.name.endswith(".tmp") or path.name.startswith("."):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if self.ttl and now - stat.st_mtime > self.ttl:
                path.unlink(missing_ok=True)
                continue
            files.append((stat.st_mtime, stat.st_size, path))
            total += stat.st_size
        if self.max_bytes <= 0:
            return
        for _mtime, size, path in sorted(files):
            if total <= self.max_bytes:
                break
            try:
                path.unlink()
                total -= size
            except OSError:
                pass
