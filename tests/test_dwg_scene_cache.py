"""Bounded DWG scene cache behaviour."""

from __future__ import annotations

from dds_core.application.dwg.scene_cache import DwgSceneCache


def _mesh(triangles: int) -> dict:
    return {"stats": {"triangles": triangles}}


def test_mesh_cache_evicts_by_entries_and_bytes() -> None:
    cache = DwgSceneCache(mesh_max_entries=2, mesh_max_bytes=500_000)
    cache.put_mesh(("a", 1, 2, 3), _mesh(10))
    cache.put_mesh(("b", 1, 2, 3), _mesh(20))
    assert cache.get_mesh(("a", 1, 2, 3)) is not None
    cache.put_mesh(("c", 1, 2, 3), _mesh(30))
    assert cache.get_mesh(("b", 1, 2, 3)) is None
    assert cache.stats()["mesh_entries"] == 2
    cache.put_mesh(("huge", 1, 2, 3), _mesh(10_000))
    assert cache.get_mesh(("huge", 1, 2, 3)) is None


def test_payload_cache_and_clear() -> None:
    cache = DwgSceneCache(payload_max_entries=2, payload_max_bytes=100_000)
    cache.put_payload(("a",), ({"stats": {"entities": 2}}, False))
    assert cache.get_payload(("a",)) is not None
    cache.put_payload(("b",), ({"stats": {"entities": 3}}, True))
    cache.put_payload(("c",), ({"stats": {"entities": 4}}, False))
    assert cache.get_payload(("a",)) is None
    cache.clear()
    assert cache.stats()["payload_entries"] == 0
    assert cache.stats()["mesh_entries"] == 0
