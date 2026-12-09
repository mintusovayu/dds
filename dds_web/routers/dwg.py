"""Read-only DWG viewer API (Phase C)."""

from __future__ import annotations

import asyncio
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from concurrent.futures import Executor
from pathlib import Path
from typing import TypeVar

from dds_core.application.dwg_asset_service import DwgAssetService
from dds_core.application.dwg_scene_service import (
    DwgSceneError,
    DwgSceneNotFoundError,
    DwgSceneTimeoutError,
    DwgSceneTooLargeError,
)
from dds_core.domain.dwg_artifacts import (
    DwgMeshArtifact,
)
from dds_core.domain.dwg_scene import (
    DwgSceneArtifact,
    IDwgSceneService,
)
from dds_core.domain.events import DwgSceneFailed
from dds_web.api_errors import ApiError, ErrorCode
from fastapi import APIRouter, HTTPException

from ..context import DocumentDeps
from ..documents import resolve_dwg_source, resolve_native_file

router = APIRouter()
_T = TypeVar("_T")
_MESH_CACHE: OrderedDict[tuple[str, int, int, int], DwgMeshArtifact] = OrderedDict()
_MESH_LOCK = threading.Lock()
_MESH_MAX_ENTRIES = 2
_MESH_MAX_BYTES = 256 * 1024 * 1024
_MESH_BYTES = 0
_PAYLOAD_CACHE: OrderedDict[tuple[object, ...], tuple[dict, bool]] = OrderedDict()
_PAYLOAD_LOCK = threading.Lock()
_PAYLOAD_MAX_ENTRIES = 16
_PAYLOAD_MAX_BYTES = 64 * 1024 * 1024
_PAYLOAD_BYTES = 0
_META_CACHE: OrderedDict[str, dict] = OrderedDict()
_META_LOCK = threading.Lock()
_META_MAX_ENTRIES = 16


_MAX_UNDERLAY_PIXELS = 64_000_000
_MAX_UNDERLAY_DIMENSION = 12_000


def _check_pixmap_limits(pixmap: object) -> None:
    width = int(getattr(pixmap, "width", 0))
    height = int(getattr(pixmap, "height", 0))
    if width <= 0 or height <= 0:
        raise ValueError("underlay image has no pixels")
    if width > _MAX_UNDERLAY_DIMENSION or height > _MAX_UNDERLAY_DIMENSION:
        raise ValueError("underlay image dimensions exceed limit")
    if width * height > _MAX_UNDERLAY_PIXELS:
        raise ValueError("underlay image pixel budget exceeded")


def _asset_service(deps: DocumentDeps) -> DwgAssetService:
    service = getattr(deps, "dwg_asset_service", None)
    if service is None:
        raise ApiError(503, ErrorCode.DWG_UNAVAILABLE, "DWG asset renderer недоступен.")
    return service


def _resolve_asset_path(
    deps: DocumentDeps, doc_id: str, raw: str, extensions: set[str]
) -> Path:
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


async def _with_dwg_slot(
    deps: DocumentDeps, factory: Callable[[], Awaitable[_T]]
) -> _T:
    """Run DWG work only after acquiring the global sidecar slot."""
    semaphore = getattr(deps, "dwg_semaphore", None)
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


async def _extract_impl(
    deps: DocumentDeps, doc_id: str, file_id: int | None = None
) -> DwgSceneArtifact:
    service = _service(deps)
    path = resolve_dwg_source(deps, doc_id, file_id)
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
        raise ApiError(504, ErrorCode.DWG_TIMEOUT, "DWG scene extraction timeout") from exc
    except DwgSceneNotFoundError as exc:
        raise ApiError(404, ErrorCode.DWG_NOT_FOUND, "DWG file not found") from exc
    except DwgSceneTooLargeError as exc:
        raise ApiError(413, ErrorCode.DWG_TOO_LARGE, "DWG file is too large") from exc
    except DwgSceneTimeoutError as exc:
        raise ApiError(504, ErrorCode.DWG_TIMEOUT, "DWG scene extraction timeout") from exc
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
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="DWG scene extraction failed") from exc


def _cached_payload(key: tuple[object, ...]) -> tuple[dict, bool] | None:
    with _PAYLOAD_LOCK:
        cached = _PAYLOAD_CACHE.get(key)
        if cached is not None:
            _PAYLOAD_CACHE.move_to_end(key)
            return cached
    return None


def _payload_weight(payload: dict) -> int:
    stats = payload.get("stats") or {}
    count = stats.get("entities") if isinstance(stats, dict) else 0
    return max(1024, int(count or 0) * 900)


def _remember_payload(key: tuple[object, ...], value: tuple[dict, bool]) -> tuple[dict, bool]:
    global _PAYLOAD_BYTES
    weight = _payload_weight(value[0])
    if weight > _PAYLOAD_MAX_BYTES:
        return value
    with _PAYLOAD_LOCK:
        _PAYLOAD_CACHE[key] = value
        _PAYLOAD_CACHE.move_to_end(key)
        _PAYLOAD_BYTES += weight
        while (
            len(_PAYLOAD_CACHE) > _PAYLOAD_MAX_ENTRIES
            or _PAYLOAD_BYTES > _PAYLOAD_MAX_BYTES
        ):
            if len(_PAYLOAD_CACHE) <= 1:
                break
            _, (old, _) = _PAYLOAD_CACHE.popitem(last=False)
            _PAYLOAD_BYTES -= _payload_weight(old)
    return value


def _query_scene(
    service: IDwgSceneService,
    scene: DwgSceneArtifact,
    layout: str,
    bbox: tuple[float, float, float, float] | None,
    limit: int,
    min_span: float,
) -> tuple[dict, bool]:
    key = (scene.file_sha256, layout, bbox, limit, min_span)
    cached = _cached_payload(key)
    if cached is not None:
        return cached
    filtered, truncated = service.query(scene, layout, bbox, limit, min_span)
    return _remember_payload(key, (filtered.to_payload(), truncated))


def _layout_artifact(
    service: IDwgSceneService, scene: DwgSceneArtifact, layout: str
) -> DwgSceneArtifact:
    method = getattr(service, "layout_artifact", None)
    return method(scene, layout) if callable(method) else scene.for_layout(layout)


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
    cached = _cached_payload(key)
    if cached is not None:
        return cached[0], cached[1], bbox
    filtered, truncated = service.query(scene, layout, bbox, limit, min_span)
    payload, truncated = _remember_payload(key, (filtered.to_payload(), truncated))
    return payload, truncated, bbox


def _executor(deps: DocumentDeps) -> Executor | None:
    return deps.api_executor or deps.scan_executor


from .dwg_assets import router as dwg_assets_router  # noqa: E402

router.include_router(dwg_assets_router)

# Public compatibility re-exports for existing imports/tests.
from .dwg_scene import (  # noqa: E402
    dwg_bootstrap,
    dwg_mesh,
    dwg_meta,
    dwg_scene,
    dwg_tile,
)
from .dwg_scene import (  # noqa: E402
    router as dwg_scene_router,
)

__all__ = [
    "dwg_bootstrap",
    "dwg_mesh",
    "dwg_meta",
    "dwg_scene",
    "dwg_tile",
]

router.include_router(dwg_scene_router)
