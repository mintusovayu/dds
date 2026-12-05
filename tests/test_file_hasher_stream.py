"""Хеширование с передачей уже прочитанных байтов."""

from __future__ import annotations

import hashlib
from pathlib import Path

from dds_core.infrastructure.file_hasher import FileHasher


def test_compute_hash_with_bytes(tmp_path: Path) -> None:
    data = b"pdf-bytes" * 1000
    path = tmp_path / "sample.pdf"
    path.write_bytes(data)
    hasher = FileHasher(chunk_size=16)
    digest, cached = hasher.compute_hash_with_bytes(str(path), 10_000)
    assert digest == hashlib.sha256(data).hexdigest()
    assert cached == data


def test_compute_hash_without_cache_for_large_file(tmp_path: Path) -> None:
    data = b"x" * 8192
    path = tmp_path / "large.pdf"
    path.write_bytes(data)
    hasher = FileHasher(chunk_size=1024)
    digest, cached = hasher.compute_hash_with_bytes(str(path), 1024)
    assert digest == hashlib.sha256(data).hexdigest()
    assert cached is None
