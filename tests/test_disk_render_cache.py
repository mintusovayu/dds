"""Дисковый кэш render-worker-а."""

from __future__ import annotations

from dds_core.infrastructure.disk_render_cache import DiskRenderCache


def test_cache_hit_builds_once(tmp_path) -> None:
    cache = DiskRenderCache(tmp_path / "cache", max_bytes=1024 * 1024)
    calls = {"n": 0}

    def build() -> bytes:
        calls["n"] += 1
        return b"png-data"

    assert cache.get_or_build("doc:1:150", build) == b"png-data"
    assert cache.get_or_build("doc:1:150", build) == b"png-data"
    assert calls["n"] == 1
    assert list((tmp_path / "cache").rglob("*.png"))


def test_cache_evicts_old_entries(tmp_path) -> None:
    cache = DiskRenderCache(tmp_path / "cache", max_bytes=10)
    for index in range(5):
        cache.get_or_build(f"key-{index}", lambda: b"x" * 8)
    total = sum(path.stat().st_size for path in (tmp_path / "cache").rglob("*.png"))
    assert total <= 10
