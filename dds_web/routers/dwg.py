"""Read-only DWG viewer API (Phase C)."""

from __future__ import annotations

import asyncio
from concurrent.futures import Executor

from dds_core.application.dwg_scene_service import (
    DwgSceneError,
    DwgSceneNotFoundError,
    DwgSceneTimeoutError,
    DwgSceneTooLargeError,
)
from dds_core.domain.dwg_scene import (
    DwgSceneArtifact,
    DwgSceneContractError,
    IDwgSceneService,
    IPlotStyleService,
)
from fastapi import APIRouter, HTTPException, Query

from ..context import DocumentDeps, DocumentDepsDep
from ..documents import resolve_native_file

router = APIRouter()


def _service(deps: DocumentDeps) -> IDwgSceneService:
    service = deps.dwg_scene_service
    if service is None:
        raise HTTPException(status_code=503, detail="DWG viewer недоступен.")
    return service


async def _extract(deps: DocumentDeps, doc_id: str) -> DwgSceneArtifact:
    service = _service(deps)
    path = resolve_native_file(deps, doc_id)
    loop = asyncio.get_running_loop()
    attempt = loop.run_in_executor(
        deps.scan_executor or deps.api_executor,
        service.extract,
        str(path),
    )
    try:
        return await asyncio.wait_for(
            attempt,
            timeout=getattr(service, "timeout_seconds", 120) + 5,
        )
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="DWG scene extraction timeout") from exc
    except DwgSceneNotFoundError as exc:
        raise HTTPException(status_code=404, detail="DWG file not found") from exc
    except DwgSceneTooLargeError as exc:
        raise HTTPException(status_code=413, detail="DWG file is too large") from exc
    except DwgSceneTimeoutError as exc:
        raise HTTPException(status_code=504, detail="DWG scene extraction timeout") from exc
    except DwgSceneError as exc:
        raise HTTPException(status_code=500, detail="DWG scene extraction failed") from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="DWG scene extraction failed") from exc


def _query_scene(
    service: IDwgSceneService,
    scene: DwgSceneArtifact,
    layout: str,
    bbox: tuple[float, float, float, float] | None,
    limit: int,
    min_span: float,
) -> tuple[dict, bool]:
    filtered, truncated = service.query(scene, layout, bbox, limit, min_span)
    return filtered.to_payload(), truncated


def _query_tile(
    service: IDwgSceneService,
    scene: DwgSceneArtifact,
    layout: str,
    z: int,
    x: int,
    y: int,
    limit: int,
    min_span: float,
) -> tuple[dict, bool, tuple[float, float, float, float]]:
    bbox = scene.for_layout(layout).tile_bbox(z, x, y)
    filtered, truncated = service.query(scene, layout, bbox, limit, min_span)
    return filtered.to_payload(), truncated, bbox


def _executor(deps: DocumentDeps) -> Executor | None:
    return deps.api_executor or deps.scan_executor


@router.get("/dwg/plotstyles")
async def dwg_plotstyles(*, deps: DocumentDepsDep) -> dict:
    service: IPlotStyleService | None = deps.plot_style_service
    if service is None:
        raise HTTPException(status_code=404, detail="CTB/STB не настроен.")
    try:
        payload = await asyncio.get_running_loop().run_in_executor(
            _executor(deps), service.load
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail="CTB/STB load failed") from exc
    if not payload.get("available"):
        raise HTTPException(status_code=404, detail="CTB/STB не настроен.")
    return payload


@router.get("/dwg/metrics")
async def dwg_metrics(*, deps: DocumentDepsDep) -> dict:
    service = _service(deps)
    metrics = getattr(service, "metrics", None)
    return metrics.snapshot() if metrics is not None else {}


@router.post("/documents/{doc_id}/dwg/index-text")
async def dwg_index_text(doc_id: str, *, deps: DocumentDepsDep) -> dict:
    service = deps.dwg_text_indexing_service
    if service is None:
        raise HTTPException(status_code=503, detail="DWG text indexing недоступен.")
    try:
        indexed = await asyncio.get_running_loop().run_in_executor(
            _executor(deps), service.index_document, doc_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid DWG text indexing request") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="DWG text indexing failed") from exc
    if not indexed:
        raise HTTPException(status_code=404, detail="Native DWG не найден")
    return {"doc_id": doc_id, "indexed": True}


@router.get("/documents/{doc_id}/dwg/meta")
async def dwg_meta(doc_id: str, *, deps: DocumentDepsDep) -> dict:
    scene = await _extract(deps, doc_id)
    return {
        "doc_id": doc_id,
        "file_sha256": scene.file_sha256,
        "acad_version": scene.acad_version,
        "layouts": [{"name": item.name, "kind": item.kind} for item in scene.layouts],
        "layers": [
            {
                "name": item.name,
                "color": item.color,
                **({"aci": item.aci} if item.aci is not None else {}),
                "visible": item.visible,
                "plottable": item.plottable,
                "entity_count": item.entity_count,
            }
            for item in scene.layers
        ],
        "extents": list(scene.extents) if scene.extents is not None else None,
        "paper_unit_mm": scene.paper_unit_mm,
        "drawing_units": scene.drawing_units,
        "plot_dpi": scene.plot_dpi,
        "stats": dict(scene.stats),
    }


@router.get("/documents/{doc_id}/dwg/scene")
async def dwg_scene(
    doc_id: str,
    layout: str = Query(default="Model", min_length=1, max_length=128),
    min_x: float | None = Query(default=None),
    min_y: float | None = Query(default=None),
    max_x: float | None = Query(default=None),
    max_y: float | None = Query(default=None),
    limit: int = Query(default=20_000, ge=1, le=200_000),
    min_span: float = Query(default=0.0, ge=0.0),
    *,
    deps: DocumentDepsDep,
) -> dict:
    scene = await _extract(deps, doc_id)
    try:
        service = _service(deps)
        supplied = [value is not None for value in (min_x, min_y, max_x, max_y)]
        if any(supplied) and not all(supplied):
            raise HTTPException(status_code=400, detail="bbox требует все min_x/min_y/max_x/max_y")
        bbox = (
            (
                min_x if min_x is not None else 0.0,
                min_y if min_y is not None else 0.0,
                max_x if max_x is not None else 0.0,
                max_y if max_y is not None else 0.0,
            )
            if all(supplied)
            else None
        )
        payload, truncated = await asyncio.get_running_loop().run_in_executor(
            _executor(deps),
            _query_scene,
            service,
            scene,
            layout,
            bbox,
            limit,
            min_span,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Layout не найден: {layout}") from exc
    except (DwgSceneContractError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="DWG scene contract violation") from exc
    payload["doc_id"] = doc_id
    payload["truncated"] = truncated
    return payload


@router.get("/documents/{doc_id}/dwg/tiles/{z}/{x}/{y}")
async def dwg_tile(
    doc_id: str,
    z: int,
    x: int,
    y: int,
    layout: str = Query(default="Model", min_length=1, max_length=128),
    limit: int = Query(default=20_000, ge=1, le=200_000),
    min_span: float = Query(default=0.0, ge=0.0),
    *,
    deps: DocumentDepsDep,
) -> dict:
    scene = await _extract(deps, doc_id)
    try:
        service = _service(deps)
        payload, truncated, _bbox = await asyncio.get_running_loop().run_in_executor(
            _executor(deps),
            _query_tile,
            service,
            scene,
            layout,
            z,
            x,
            y,
            limit,
            min_span,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Layout не найден: {layout}") from exc
    except DwgSceneContractError as exc:
        raise HTTPException(status_code=500, detail="DWG scene contract violation") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid DWG tile request") from exc
    payload.update({"doc_id": doc_id, "tile": {"z": z, "x": x, "y": y}, "truncated": truncated})
    return payload
