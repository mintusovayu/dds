"""DWG viewer router contract tests without a live server."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_web.routers.dwg import (
    dwg_bootstrap,
    dwg_mesh,
    dwg_meta,
    dwg_scene,
    dwg_tile,
)
from fastapi import HTTPException


class FakeService:
    timeout_seconds = 5

    def __init__(self, scene) -> None:
        self.scene = scene
        self.calls = 0

    def extract(self, path: str):
        self.calls += 1
        assert path.endswith("native.dwg")
        return self.scene

    def extract_layout(self, path: str, layout: str):
        self.calls += 1
        if layout == "auto":
            layout = next(
                (item.name for item in self.scene.layouts if item.kind == "paper"),
                self.scene.layouts[0].name,
            )
        filtered = self.scene.for_layout(layout)
        return filtered

    def query(self, scene, layout, bbox, limit, min_span=0.0):
        return scene.for_layout(layout).filter_bbox(bbox, limit, min_span)


def _deps(tmp_path: Path, scene):
    native = tmp_path / "native.dwg"
    native.write_bytes(b"x")
    repository = SimpleNamespace(for_doc=lambda _doc_id: ("doc", native.name))
    service = FakeService(scene)

    class FakeMeta:
        def extract(self, _path, *, limits):
            del limits
            return {
                "meta_version": 1,
                "file_sha256": scene.file_sha256,
                "acad_version": scene.acad_version,
                "layouts": [
                    {"name": item.name, "kind": item.kind} for item in scene.layouts
                ],
                "layers": [
                    {
                        "name": item.name,
                        "color": item.color,
                        "visible": item.visible,
                        "plottable": item.plottable,
                        "entity_count": item.entity_count,
                    }
                    for item in scene.layers
                ],
                "extents": list(scene.extents) if scene.extents else None,
                "layout_extents": {
                    item.name: (list(scene.extents) if scene.extents else None)
                    for item in scene.layouts
                },
                "paper_unit_mm": scene.paper_unit_mm,
                "drawing_units": scene.drawing_units,
                "plot_dpi": scene.plot_dpi,
                "stats": dict(scene.stats),
            }

    return SimpleNamespace(
        dwg_scene_service=service,
        dwg_meta_extractor=FakeMeta(),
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
    assert meta["layout_extents"]["Model"] == meta["extents"]
    payload = asyncio.run(
        dwg_scene("doc", "Model", None, None, None, None, 20_000, 0.0, deps=deps)
    )
    assert payload["scene_format_version"] == 3
    assert payload["entities"]
    with pytest.raises(HTTPException) as exc:
        asyncio.run(dwg_scene("doc", "Missing", deps=deps))
    assert exc.value.status_code == 404


def test_bootstrap_route(scene_factory, tmp_path: Path) -> None:
    deps = _deps(tmp_path, scene_factory())
    payload = asyncio.run(dwg_bootstrap("doc", "Model", deps=deps))
    assert payload["entities"]
    assert payload["layouts"]


def test_bootstrap_auto_prefers_paper_layout(scene_factory, tmp_path: Path) -> None:
    import dataclasses

    from dds_core.domain.dwg_scene import DwgSceneLayout

    base = scene_factory()
    paper_entity = dataclasses.replace(base.entities[0], handle="2", layout="Лист0", space="paper")
    paper = dataclasses.replace(
        base,
        layouts=(*base.layouts, DwgSceneLayout("Лист0", "paper")),
        entities=(*base.entities, paper_entity),
    )
    deps = _deps(tmp_path, paper)
    payload = asyncio.run(dwg_bootstrap("doc", "auto", deps=deps))
    assert payload["entities"]
    assert {entity["layout"] for entity in payload["entities"]} == {"Лист0"}


def test_missing_service_is_503(tmp_path: Path) -> None:
    deps = _deps(tmp_path, None)
    deps.dwg_scene_service = None
    deps.dwg_meta_extractor = None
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



def test_mesh_route_delegates(tmp_path: Path) -> None:
    deps = _deps(tmp_path, __import__("tests.test_dwg_scene", fromlist=["_scene"])._scene())
    calls = {"count": 0}

    def _extract(_path, *, limits, max_triangles=None):
        del limits, max_triangles
        calls["count"] += 1
        return {
            "mesh_version": 1,
            "triangles": [],
            "stats": {"triangles": 0},
        }

    deps.dwg_mesh_extractor = SimpleNamespace(extract=_extract)
    payload = asyncio.run(dwg_mesh("doc", deps=deps))
    assert payload["mesh_version"] == 1
    again = asyncio.run(dwg_mesh("doc", deps=deps))
    assert again is payload
    assert calls["count"] == 1
