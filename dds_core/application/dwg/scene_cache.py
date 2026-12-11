"""Bounded in-process cache for DWG viewer payloads and mesh artifacts."""

from __future__ import annotations

import threading
from collections import OrderedDict

from ...domain.dwg_artifacts import DwgMeshArtifact


class DwgSceneCache:
    """Thread-safe LRU caches with entry and byte budgets."""

    def __init__(
        self,
        *,
        mesh_max_entries: int = 2,
        mesh_max_bytes: int = 256 * 1024 * 1024,
        payload_max_entries: int = 16,
        payload_max_bytes: int = 64 * 1024 * 1024,
    ) -> None:
        self._mesh_max_entries = max(1, mesh_max_entries)
        self._mesh_max_bytes = max(1, mesh_max_bytes)
        self._payload_max_entries = max(1, payload_max_entries)
        self._payload_max_bytes = max(1, payload_max_bytes)
        self._mesh: OrderedDict[tuple[str, int, int, int], DwgMeshArtifact] = OrderedDict()
        self._payload: OrderedDict[tuple[object, ...], tuple[dict, bool]] = OrderedDict()
        self._mesh_bytes = 0
        self._payload_bytes = 0
        self._lock = threading.Lock()

    @staticmethod
    def _mesh_weight(payload: DwgMeshArtifact) -> int:
        return max(1024, int(payload.get("stats", {}).get("triangles", 0)) * 100)

    @staticmethod
    def _payload_weight(payload: dict) -> int:
        stats = payload.get("stats") or {}
        count = stats.get("entities") if isinstance(stats, dict) else 0
        return max(1024, int(count or 0) * 900)

    def get_mesh(self, key: tuple[str, int, int, int]) -> DwgMeshArtifact | None:
        with self._lock:
            value = self._mesh.get(key)
            if value is not None:
                self._mesh.move_to_end(key)
            return value

    def put_mesh(self, key: tuple[str, int, int, int], value: DwgMeshArtifact) -> None:
        weight = self._mesh_weight(value)
        if weight > self._mesh_max_bytes:
            return
        with self._lock:
            old = self._mesh.pop(key, None)
            if old is not None:
                self._mesh_bytes -= self._mesh_weight(old)
            self._mesh[key] = value
            self._mesh_bytes += weight
            while (
                len(self._mesh) > self._mesh_max_entries or self._mesh_bytes > self._mesh_max_bytes
            ):
                if len(self._mesh) <= 1:
                    break
                _, evicted = self._mesh.popitem(last=False)
                self._mesh_bytes -= self._mesh_weight(evicted)

    def get_payload(self, key: tuple[object, ...]) -> tuple[dict, bool] | None:
        with self._lock:
            value = self._payload.get(key)
            if value is not None:
                self._payload.move_to_end(key)
            return value

    def put_payload(self, key: tuple[object, ...], value: tuple[dict, bool]) -> None:
        weight = self._payload_weight(value[0])
        if weight > self._payload_max_bytes:
            return
        with self._lock:
            old = self._payload.pop(key, None)
            if old is not None:
                self._payload_bytes -= self._payload_weight(old[0])
            self._payload[key] = value
            self._payload_bytes += weight
            while (
                len(self._payload) > self._payload_max_entries
                or self._payload_bytes > self._payload_max_bytes
            ):
                if len(self._payload) <= 1:
                    break
                _, evicted = self._payload.popitem(last=False)
                self._payload_bytes -= self._payload_weight(evicted[0])

    def clear(self) -> None:
        with self._lock:
            self._mesh.clear()
            self._payload.clear()
            self._mesh_bytes = 0
            self._payload_bytes = 0

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "mesh_entries": len(self._mesh),
                "mesh_bytes": self._mesh_bytes,
                "payload_entries": len(self._payload),
                "payload_bytes": self._payload_bytes,
            }


DWG_SCENE_CACHE = DwgSceneCache()
