"""DWG viewer router contract tests without a live server."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_web.routers.dwg import dwg_index_text, dwg_meta, dwg_scene, dwg_tile
from fastapi import HTTPException


class FakeService:
    def __init__(self, scene) -> None:
        self.scene = scene
        self.calls = 0

    def extract(self, path: str):
        self.calls += 1
        assert path.endswith("native.dwg")
        return self.scene

    def query(self, scene, layout, bbox, limit, min_span=0.0):
        return scene.for_layout(layout).filter_bbox(bbox, limit, min_span)


def _deps(tmp_path: Path, scene):
    native = tmp_path / "native.dwg"
    native.write_bytes(b"x")
    repository = SimpleNamespace(for_doc=lambda _doc_id: ("doc", native.name))
    service = FakeService(scene)
    return SimpleNamespace(
        dwg_scene_service=service,
        native_file_repository=repository,
        rd_directory=str(tmp_path),
        scan_executor=None,
        api_executor=__import__("concurrent.futures", fromlist=["ThreadPoolExecutor"]).ThreadPoolExecutor(max_workers=1),
    )


def test_meta_and_scene_route(scene_factory, tmp_path: Path) -> None:
    scene = scene_factory()
    deps = _deps(tmp_path, scene)
    meta = asyncio.run(dwg_meta("doc", deps=deps))
    assert meta["layouts"][0]["name"] == "Model"
    payload = asyncio.run(
        dwg_scene("doc", "Model", None, None, None, None, 20_000, 0.0, deps=deps)
    )
    assert payload["scene_format_version"] == 3
    assert payload["entities"]
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dwg_scene("doc", "Missing", deps=deps))
    assert exc.value.status_code == 404


def test_missing_service_is_503(tmp_path: Path) -> None:
    deps = _deps(tmp_path, None)
    deps.dwg_scene_service = None
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dwg_meta("doc", deps=deps))
    assert exc.value.status_code == 503


def test_scene_bbox_and_partial_bbox(scene_factory, tmp_path: Path) -> None:
    deps = _deps(tmp_path, scene_factory())
    payload = asyncio.run(
        dwg_scene("doc", "Model", 100.0, 100.0, 200.0, 200.0, 10, 0.0, deps=deps)
    )
    assert payload["entities"] == []
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dwg_scene("doc", "Model", 0.0, 0.0, None, None, 10, 0.0, deps=deps))
    assert exc.value.status_code == 400


def test_tile_route(scene_factory, tmp_path: Path) -> None:
    deps = _deps(tmp_path, scene_factory())
    payload = asyncio.run(dwg_tile("doc", 0, 0, 0, "Model", 10, 0.0, deps=deps))
    assert payload["tile"] == {"z": 0, "x": 0, "y": 0}
    assert payload["entities"]
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dwg_tile("doc", 0, 1, 0, "Model", 10, 0.0, deps=deps))
    assert exc.value.status_code == 400


def test_index_text_endpoint(tmp_path: Path) -> None:
    deps = _deps(tmp_path, __import__("tests.test_dwg_scene", fromlist=["_scene"])._scene())
    deps.dwg_text_indexing_service = SimpleNamespace(index_document=lambda _: True)
    payload = asyncio.run(dwg_index_text("doc", deps=deps))
    assert payload == {"doc_id": "doc", "indexed": True}
    deps.dwg_text_indexing_service = SimpleNamespace(index_document=lambda _: False)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dwg_index_text("doc", deps=deps))
    assert exc.value.status_code == 404
