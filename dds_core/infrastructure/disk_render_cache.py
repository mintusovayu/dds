"""Дисковый LRU-кэш PNG для render-worker-а."""

from __future__ import annotations

import hashlib
import os
import threading
import time
from collections.abc import Callable
from pathlib import Path


class DiskRenderCache:
    """Атомарный дисковый кэш с ограничением общего размера."""

    def __init__(self, root: str | Path, max_bytes: int) -> None:
        self._root = Path(root)
        self._root.mkdir(parents=True, exist_ok=True)
        self._max_bytes = max(0, max_bytes)
        self._locks_guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    def _path(self, key: str) -> Path:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self._root / digest[:2] / f"{digest}.png"

    def _lock(self, key: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(key, threading.Lock())

    def get_or_build(
        self,
        key: str,
        builder: Callable[[], bytes],
    ) -> bytes:
        path = self._path(key)
        with self._lock(key):
            if path.is_file():
                try:
                    data = path.read_bytes()
                    if data:
                        os.utime(path, None)
                        return data
                except OSError:
                    pass
            data = builder()
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.{time.time_ns()}.tmp")
            try:
                tmp.write_bytes(data)
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
            self._cleanup()
            return data

    def cleanup(self, max_age_seconds: float = 7 * 24 * 60 * 60) -> int:
        """Remove expired files and enforce the byte budget."""
        if max_age_seconds <= 0 and self._max_bytes <= 0:
            return 0
        removed = 0
        now = time.time()
        files: list[tuple[float, int, Path]] = []
        total = 0
        for path in self._root.rglob("*.png"):
            try:
                st = path.stat()
            except OSError:
                continue
            if max_age_seconds > 0 and now - st.st_mtime > max_age_seconds:
                try:
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
                continue
            files.append((st.st_mtime, st.st_size, path))
            total += st.st_size
        if self._max_bytes > 0:
            for _mtime, size, path in sorted(files):
                if total <= self._max_bytes:
                    break
                try:
                    path.unlink()
                    removed += 1
                    total -= size
                except OSError:
                    pass
        return removed

    def _cleanup(self) -> None:
        if self._max_bytes <= 0:
            return
        files: list[tuple[float, int, Path]] = []
        total = 0
        try:
            for path in self._root.rglob("*.png"):
                try:
                    st = path.stat()
                except OSError:
                    continue
                files.append((st.st_mtime, st.st_size, path))
                total += st.st_size
            if total <= self._max_bytes:
                return
            for _mtime, size, path in sorted(files):
                try:
                    path.unlink()
                    total -= size
                except OSError:
                    pass
                if total <= self._max_bytes:
                    break
        except OSError:
            return
