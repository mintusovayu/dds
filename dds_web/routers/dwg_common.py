"""Shared DWG router helpers and bounded caches.

Keeping these out of ``dwg`` removes the router-level import cycle:
``dwg`` -> ``dwg_assets``/``dwg_scene`` -> ``dwg_common``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from concurrent.futures import Executor
from pathlib import Path
from typing import TypeVar

from dds_core.application.dwg.asset_service import DwgAssetService
from dds_core.application.dwg.scene_cache import DWG_SCENE_CACHE
from dds_core.application.dwg.scene_service import (
    DwgSceneError,
    DwgSceneNotFoundError,
    DwgSceneTimeoutError,
    DwgSceneTooLargeError,
)
from dds_core.domain.dwg_scene import DwgSceneArtifact, IDwgSceneService
from dds_core.domain.events import DwgSceneFailed
from dds_web.api_errors import ApiError, ErrorCode
from fastapi import HTTPException

from ..context import DocumentDeps
from ..documents import resolve_dwg_source, resolve_native_file

_T = TypeVar("_T")


def _asset_service(deps: DocumentDeps) -> DwgAssetService:
    service = deps.dwg_asset_service
    if service is None:
        raise ApiError(503, ErrorCode.DWG_UNAVAILABLE, "DWG asset renderer недоступен.")
    return service


def _resolve_asset_path(deps: DocumentDeps, doc_id: str, raw: str, extensions: set[str]) -> Path:
    service = _asset_service(deps)
    try:
        return service.resolve(
            native_path=resolve_native_file(deps, doc_id),
            rd_directory=deps.rd_directory,
            raw=raw,
            extensions=extensions,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Asset is not available") from exc
    except ValueError as exc:
        if "too large" in str(exc).lower():
            raise HTTPException(status_code=413, detail="Asset is too large") from exc
        raise HTTPException(status_code=404, detail="Asset is not available") from exc


def _resolve_underlay_path(deps: DocumentDeps, doc_id: str, raw: str) -> Path:
    return _resolve_asset_path(
        deps,
        doc_id,
        raw,
        {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"},
    )


def _service(deps: DocumentDeps) -> IDwgSceneService:
    service = deps.dwg_scene_service
    if service is None:
        raise ApiError(503, ErrorCode.DWG_UNAVAILABLE, "DWG viewer недоступен.")
    return service


async def _with_dwg_slot(deps: DocumentDeps, factory: Callable[[], Awaitable[_T]]) -> _T:
    """Run DWG work only after acquiring the global sidecar slot."""
    semaphore = deps.dwg_semaphore
    if semaphore is None:
        return await factory()
    async with semaphore:
        return await factory()


async def _extract_layout(
    deps: DocumentDeps,
    doc_id: str,
    layout: str,
    file_id: int | None = None,
) -> DwgSceneArtifact:
    service = _service(deps)
    path = resolve_dwg_source(deps, doc_id, file_id)
    loop = asyncio.get_running_loop()
    attempt = loop.run_in_executor(
        deps.scan_executor or deps.api_executor,
        service.extract_layout,
        str(path),
        layout,
    )
    try:
        return await asyncio.wait_for(attempt, timeout=service.timeout_seconds + 5)
    except TimeoutError as exc:
        raise ApiError(504, ErrorCode.DWG_TIMEOUT, "DWG scene extraction timeout") from exc
    except DwgSceneNotFoundError as exc:
        raise ApiError(404, ErrorCode.DWG_NOT_FOUND, "DWG file not found") from exc
    except DwgSceneTooLargeError as exc:
        raise ApiError(413, ErrorCode.DWG_TOO_LARGE, "DWG file is too large") from exc
    except DwgSceneTimeoutError as exc:
        raise ApiError(504, ErrorCode.DWG_TIMEOUT, "DWG scene extraction timeout") from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Layout не найден: {layout}") from exc
    except DwgSceneError as exc:
        if deps.event_bus is not None:
            deps.event_bus.publish(
                DwgSceneFailed(
                    source="DwgSceneService",
                    doc_id=doc_id,
                    layout="all",
                    reason=str(exc),
                )
            )
        raise HTTPException(status_code=500, detail="DWG scene extraction failed") from exc


def _layout_artifact(
    service: IDwgSceneService, scene: DwgSceneArtifact, layout: str
) -> DwgSceneArtifact:
    method = getattr(service, "layout_artifact", None)
    return method(scene, layout) if callable(method) else scene.for_layout(layout)


def _query_scene(
    service: IDwgSceneService,
    scene: DwgSceneArtifact,
    layout: str,
    bbox: tuple[float, float, float, float] | None,
    limit: int,
    min_span: float,
) -> tuple[dict, bool]:
    key = (scene.file_sha256, layout, bbox, limit, min_span)
    cached = DWG_SCENE_CACHE.get_payload(key)
    if cached is not None:
        return cached
    filtered, truncated = service.query(scene, layout, bbox, limit, min_span)
    value = (filtered.to_payload(), truncated)
    DWG_SCENE_CACHE.put_payload(key, value)
    return value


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
    bbox = _layout_artifact(service, scene, layout).tile_bbox(z, x, y)
    key = (scene.file_sha256, layout, bbox, limit, min_span)
    cached = DWG_SCENE_CACHE.get_payload(key)
    if cached is not None:
        return cached[0], cached[1], bbox
    filtered, truncated = service.query(scene, layout, bbox, limit, min_span)
    payload = filtered.to_payload()
    DWG_SCENE_CACHE.put_payload(key, (payload, truncated))
    return payload, truncated, bbox


def _executor(deps: DocumentDeps) -> Executor | None:
    return deps.api_executor or deps.scan_executor
