"""DWG scene, metadata, bootstrap, tiles and mesh endpoints."""

from __future__ import annotations

import asyncio
from typing import Any

from dds_core.application.dwg.overlay_service import OverlayCheck, check_overlay
from dds_core.application.dwg.scene_cache import DWG_SCENE_CACHE
from dds_core.domain.dwg import DwgExtractorError, DwgLimits
from dds_core.domain.dwg_artifacts import (
    DwgArtifactContractError,
    DwgMeshArtifact,
    validate_meta_payload,
)
from dds_core.domain.dwg_scene import DwgSceneContractError
from fastapi import APIRouter, HTTPException, Query

from ..api_errors import ApiError
from ..context import DocumentDepsDep
from ..documents import resolve_document_file, resolve_dwg_source
from ..schemas.dwg import DwgPayloadResponse
from .dwg_common import (
    _executor,
    _extract_layout,
    _query_scene,
    _query_tile,
    _service,
    _with_dwg_slot,
)

router = APIRouter()


@router.get("/documents/{doc_id}/dwg/mesh")
async def dwg_mesh(
    doc_id: str,
    max_triangles: int = Query(default=200_000, ge=1_000, le=1_000_000),
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> DwgMeshArtifact:
    extractor = deps.dwg_mesh_extractor
    if extractor is None:
        raise ApiError(status_code=503, detail="DWG 3D mesh недоступен.")
    path = resolve_dwg_source(deps, doc_id, file_id)
    limits = getattr(deps.dwg_scene_service, "limits", None) or DwgLimits()
    stat = path.stat()
    cache_key = (str(path), stat.st_mtime_ns, stat.st_size, max_triangles)
    cached = DWG_SCENE_CACHE.get_mesh(cache_key)
    if cached is not None:
        return cached
    try:
        payload = await _with_dwg_slot(
            deps,
            lambda: asyncio.get_running_loop().run_in_executor(
                _executor(deps),
                lambda: extractor.extract(str(path), limits=limits, max_triangles=max_triangles),
            ),
        )
    except TimeoutError as exc:
        raise ApiError(status_code=504, detail="DWG mesh extraction timeout") from exc
    except DwgExtractorError as exc:
        text = str(exc).lower()
        if "timed out" in text:
            raise ApiError(status_code=504, detail="DWG mesh extraction timeout") from exc
        if "exceeds viewer size limit" in text:
            raise ApiError(status_code=413, detail="DWG file is too large") from exc
        raise ApiError(status_code=500, detail="DWG mesh extraction failed") from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise ApiError(status_code=500, detail="DWG mesh extraction failed") from exc
    if not isinstance(payload, dict):
        raise ApiError(status_code=500, detail="DWG mesh payload is invalid")
    DWG_SCENE_CACHE.put_mesh(cache_key, payload)
    return payload


@router.get("/documents/{doc_id}/dwg/bootstrap", response_model=DwgPayloadResponse)
async def dwg_bootstrap(
    doc_id: str,
    layout: str = Query(default="auto", min_length=1, max_length=128),
    limit: int = Query(default=50_000, ge=100, le=200_000),
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    scene = await _with_dwg_slot(deps, lambda: _extract_layout(deps, doc_id, layout, file_id))
    if not scene.layouts or not scene.entities:
        payload = scene.to_payload() or {}
        payload["doc_id"] = doc_id
        payload["truncated"] = False
        payload["empty"] = True
        payload["message"] = "DWG не содержит отображаемых примитивов."
        return payload
    service = _service(deps)
    limit = limit if isinstance(limit, int) else 50_000
    effective_layout = layout
    if layout == "auto" and scene.layouts:
        counts = {
            candidate.name: sum(1 for entity in scene.entities if entity.layout == candidate.name)
            for candidate in scene.layouts
        }
        paper = [
            candidate.name
            for candidate in scene.layouts
            if candidate.kind == "paper" and counts.get(candidate.name, 0) > 0
        ]
        effective_layout = (
            max(paper, key=lambda name: counts[name])
            if paper
            else max(counts, key=lambda name: counts[name])
        )
    payload, truncated = _query_scene(service, scene, effective_layout, None, limit, 0.0)
    payload = dict(payload)
    payload["doc_id"] = doc_id
    raw_stats = payload.get("stats")
    stats: dict[str, Any] = raw_stats if isinstance(raw_stats, dict) else {}
    payload["truncated"] = bool(
        truncated
        or stats.get("truncated_entities")
        or stats.get("viewport_truncated")
        or len(payload.get("entities") or []) < len(scene.entities)
    )
    return payload


@router.get("/documents/{doc_id}/dwg/meta", response_model=DwgPayloadResponse)
async def dwg_meta(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    meta_extractor = getattr(deps, "dwg_meta_extractor", None)
    if meta_extractor is None:
        raise ApiError(status_code=503, detail="DWG meta недоступен.")
    path = resolve_dwg_source(deps, doc_id, file_id)
    limits = getattr(deps.dwg_scene_service, "limits", None) or DwgLimits()
    try:
        payload = await _with_dwg_slot(
            deps,
            lambda: asyncio.get_running_loop().run_in_executor(
                _executor(deps),
                lambda: meta_extractor.extract(str(path), limits=limits),
            ),
        )
    except TimeoutError as exc:
        raise ApiError(status_code=504, detail="DWG meta timeout") from exc
    except DwgExtractorError as exc:
        text = str(exc).lower()
        if "timed out" in text:
            raise ApiError(status_code=504, detail="DWG meta timeout") from exc
        if "exceeds viewer size limit" in text:
            raise ApiError(status_code=413, detail="DWG file is too large") from exc
        raise ApiError(status_code=500, detail="DWG meta failed") from exc
    except Exception as exc:
        raise ApiError(status_code=500, detail="DWG meta failed") from exc
    try:
        validated = validate_meta_payload(payload)
    except DwgArtifactContractError as exc:
        raise ApiError(status_code=500, detail="DWG meta invalid") from exc
    return {**validated, "doc_id": doc_id}


@router.get("/documents/{doc_id}/dwg/scene", response_model=DwgPayloadResponse)
async def dwg_scene(
    doc_id: str,
    layout: str = Query(default="Model", min_length=1, max_length=128),
    min_x: float | None = Query(default=None),
    min_y: float | None = Query(default=None),
    max_x: float | None = Query(default=None),
    max_y: float | None = Query(default=None),
    limit: int = Query(default=20_000, ge=1, le=200_000),
    min_span: float = Query(default=0.0, ge=0.0),
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    scene = await _with_dwg_slot(deps, lambda: _extract_layout(deps, doc_id, layout, file_id))
    try:
        service = _service(deps)
        supplied = [value is not None for value in (min_x, min_y, max_x, max_y)]
        if any(supplied) and not all(supplied):
            raise ApiError(status_code=400, detail="bbox требует все min_x/min_y/max_x/max_y")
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
        raise ApiError(status_code=404, detail=f"Layout не найден: {layout}") from exc
    except (DwgSceneContractError, ValueError) as exc:
        raise ApiError(status_code=500, detail="DWG scene contract violation") from exc
    payload = dict(payload)
    payload["doc_id"] = doc_id
    payload["truncated"] = truncated
    return payload


@router.get("/documents/{doc_id}/dwg/overlay-check", response_model=DwgPayloadResponse)
async def dwg_overlay_check(
    doc_id: str,
    layout: str = Query(default="Model", min_length=1, max_length=128),
    page: int = Query(default=0, ge=0),
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """Check whether the DWG print boundary can be placed on a PDF page."""
    doc = await asyncio.get_running_loop().run_in_executor(
        deps.api_executor, deps.search_engine.get_document_info, doc_id
    )
    if doc is None:
        raise ApiError(status_code=404, detail="Документ не найден")
    scene = await _with_dwg_slot(deps, lambda: _extract_layout(deps, doc_id, layout, file_id))
    pdf_path = resolve_document_file(deps, doc)
    result: OverlayCheck = await asyncio.get_running_loop().run_in_executor(
        _executor(deps),
        check_overlay,
        scene.to_payload() or {},
        pdf_path,
        page,
        layout,
    )
    return {
        "compatible": result.compatible,
        "layout": result.layout,
        "crop": list(result.crop) if result.crop else None,
        "hit2": result.hit2,
        "reason": result.reason,
        "mode": result.mode,
        "page_rect": list(result.page_rect) if result.page_rect else None,
    }


@router.get("/documents/{doc_id}/dwg/tiles/{z}/{x}/{y}", response_model=DwgPayloadResponse)
async def dwg_tile(
    doc_id: str,
    z: int,
    x: int,
    y: int,
    layout: str = Query(default="Model", min_length=1, max_length=128),
    limit: int = Query(default=20_000, ge=1, le=200_000),
    min_span: float = Query(default=0.0, ge=0.0),
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    scene = await _with_dwg_slot(deps, lambda: _extract_layout(deps, doc_id, layout, file_id))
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
        raise ApiError(status_code=404, detail=f"Layout не найден: {layout}") from exc
    except DwgSceneContractError as exc:
        raise ApiError(status_code=500, detail="DWG scene contract violation") from exc
    except ValueError as exc:
        raise ApiError(status_code=400, detail="invalid DWG tile request") from exc
    payload = dict(payload)
    payload.update({"doc_id": doc_id, "tile": {"z": z, "x": x, "y": y}, "truncated": truncated})
    return payload


# Assets live in a separate module; import after helpers are defined.
