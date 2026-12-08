"""Read-only DWG viewer API (Phase C)."""

from __future__ import annotations

import asyncio
import hashlib
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from concurrent.futures import Executor
from pathlib import Path
from typing import Any, TypeVar

from dds_core.application.dwg_asset_service import DwgAssetService
from dds_core.application.dwg_scene_service import (
    DwgSceneError,
    DwgSceneNotFoundError,
    DwgSceneTimeoutError,
    DwgSceneTooLargeError,
)
from dds_core.domain.dwg import DwgExtractorError, DwgLimits
from dds_core.domain.dwg_artifacts import (
    DwgArtifactContractError,
    DwgMeshArtifact,
    validate_meta_payload,
)
from dds_core.domain.dwg_scene import (
    DwgSceneArtifact,
    DwgSceneContractError,
    IDwgSceneService,
    IPlotStyleService,
)
from fastapi import APIRouter, HTTPException, Query, Request, Response

from ..context import DocumentDeps, DocumentDepsDep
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
        raise HTTPException(status_code=503, detail="DWG asset renderer недоступен.")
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
        raise HTTPException(status_code=503, detail="DWG viewer недоступен.")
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
        raise HTTPException(status_code=504, detail="DWG scene extraction timeout") from exc
    except DwgSceneNotFoundError as exc:
        raise HTTPException(status_code=404, detail="DWG file not found") from exc
    except DwgSceneTooLargeError as exc:
        raise HTTPException(status_code=413, detail="DWG file is too large") from exc
    except DwgSceneTimeoutError as exc:
        raise HTTPException(status_code=504, detail="DWG scene extraction timeout") from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Layout не найден: {layout}") from exc
    except DwgSceneError as exc:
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
        raise HTTPException(status_code=503, detail="DWG 3D mesh недоступен.")
    path = resolve_dwg_source(deps, doc_id, file_id)
    limits = getattr(deps.dwg_scene_service, "limits", None) or DwgLimits()
    stat = path.stat()
    cache_key = (str(path), stat.st_mtime_ns, stat.st_size, max_triangles)
    with _MESH_LOCK:
        cached = _MESH_CACHE.get(cache_key)
        if cached is not None:
            _MESH_CACHE.move_to_end(cache_key)
            return cached
    try:
        payload = await _with_dwg_slot(
            deps,
            lambda: asyncio.get_running_loop().run_in_executor(
                _executor(deps),
                lambda: extractor.extract(
                    str(path), limits=limits, max_triangles=max_triangles
                ),
            ),
        )
    except TimeoutError as exc:
        raise HTTPException(status_code=504, detail="DWG mesh extraction timeout") from exc
    except DwgExtractorError as exc:
        text = str(exc).lower()
        if "timed out" in text:
            raise HTTPException(status_code=504, detail="DWG mesh extraction timeout") from exc
        if "exceeds viewer size limit" in text:
            raise HTTPException(status_code=413, detail="DWG file is too large") from exc
        raise HTTPException(status_code=500, detail="DWG mesh extraction failed") from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="DWG mesh extraction failed") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=500, detail="DWG mesh payload is invalid")
    weight = max(1024, int(payload.get("stats", {}).get("triangles", 0)) * 100)
    if weight <= _MESH_MAX_BYTES:
        global _MESH_BYTES
        with _MESH_LOCK:
            _MESH_CACHE[cache_key] = payload
            _MESH_CACHE.move_to_end(cache_key)
            _MESH_BYTES += weight
            while (
                len(_MESH_CACHE) > _MESH_MAX_ENTRIES
                or _MESH_BYTES > _MESH_MAX_BYTES
            ):
                if len(_MESH_CACHE) <= 1:
                    break
                _, old_payload = _MESH_CACHE.popitem(last=False)
                _MESH_BYTES -= max(
                    1024,
                    int(old_payload.get("stats", {}).get("triangles", 0)) * 100,
                )
    return payload


@router.get("/documents/{doc_id}/dwg/image")
async def dwg_image(
    doc_id: str,
    request: Request,
    path: str | None = Query(default=None, min_length=1, max_length=4096),
    ref: str | None = Query(default=None, min_length=1, max_length=256),
    *,
    deps: DocumentDepsDep,
) -> Response:
    if ref is not None:
        import os
        import tempfile
        import time
        from pathlib import Path as _Path

        directory = _Path(os.environ.get("DDS_DWG_ASSET_CACHE", _Path(tempfile.gettempdir()) / "dds-dwg-assets"))
        name = _Path(ref).name
        if name != ref or not name or name.startswith("."):
            raise HTTPException(status_code=404, detail="Image not found")
        target = directory / name
        try:
            now = time.time()
            cached = sorted(
                (item for item in directory.iterdir() if item.is_file()),
                key=lambda item: item.stat().st_mtime,
            )
            total = sum(item.stat().st_size for item in cached)
            for item in cached:
                if total <= 512 * 1024 * 1024 and now - item.stat().st_mtime <= 7 * 86400:
                    break
                total -= item.stat().st_size
                if item != target:
                    item.unlink(missing_ok=True)
            content = target.read_bytes()
        except OSError as exc:
            raise HTTPException(status_code=404, detail="Image not found") from exc
        if len(content) > 32 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Image is too large")
        etag = '"' + hashlib.sha256(content).hexdigest()[:32] + '"'
        headers = {"Cache-Control": "private, max-age=86400", "ETag": etag}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        suffix = name.lower()
        media = (
            "image/png" if suffix.endswith(".png")
            else "image/jpeg" if suffix.endswith((".jpg", ".jpeg"))
            else "image/gif" if suffix.endswith(".gif")
            else "image/bmp" if suffix.endswith(".bmp")
            else "image/x-emf" if suffix.endswith(".emf")
            else "image/x-wmf"
        )
        return Response(content=content, media_type=media, headers=headers)
    if path is None:
        raise HTTPException(status_code=400, detail="Image path or ref is required")
    resolved = _resolve_asset_path(
        deps, doc_id, path, {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".emf", ".wmf"}
    )
    try:
        content = resolved.read_bytes()
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Raster image is not available") from exc
    suffix = resolved.suffix.lower()
    media = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".bmp": "image/bmp", ".gif": "image/gif", ".tif": "image/png", ".tiff": "image/png", ".emf": "image/x-emf", ".wmf": "image/x-wmf"}[suffix]
    if suffix in {".tif", ".tiff"}:
        service = _asset_service(deps)
        try:
            content = await asyncio.get_running_loop().run_in_executor(_executor(deps), service.render_tiff, content)
        except Exception as exc:
            raise HTTPException(status_code=500, detail="TIFF conversion failed") from exc
    etag = '"' + hashlib.sha256(content).hexdigest()[:32] + '"'
    headers = {"Cache-Control": "private, max-age=3600", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=content, media_type=media, headers=headers)


@router.get("/documents/{doc_id}/dwg/pdf-pair")
async def dwg_pdf_pair(
    doc_id: str,
    layout: str = Query(default="Model", min_length=1, max_length=128),
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """Return the aligned PDF/DWG pair contract for the embedded viewer.

    The present implementation exposes the DWG paper bounds and a
    paper-bounds alignment transform. PDF page geometry is rendered
    client-side from the document render endpoint.
    """
    try:
        scene = await _with_dwg_slot(
            deps, lambda: _extract_layout(deps, doc_id, layout, file_id)
        )
    except HTTPException as exc:
        return {"available": False, "reason": exc.detail}
    extents = scene.extents
    if not extents or len(extents) != 6:
        return {"available": False, "reason": "DWG layout has no extents"}
    return {
        "available": True,
        "layout": layout,
        "bounds": list(extents),
        "alignment": {
            "mode": "paper-bounds",
            "scale": 1.0,
            "offset": [0.0, 0.0],
        },
    }


@router.get("/documents/{doc_id}/dwg/underlay/{handle}")
async def dwg_underlay(
    doc_id: str,
    handle: str,
    request: Request,
    layout: str = Query(default="Model", min_length=1, max_length=128),
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> Response:
    scene = await _with_dwg_slot(deps, lambda: _extract_layout(deps, doc_id, layout, file_id))
    entity = next(
        (
            item
            for item in scene.entities
            if item.handle == handle and item.underlay is not None
        ),
        None,
    )
    if entity is None or entity.underlay is None:
        raise HTTPException(status_code=404, detail="Underlay not found")
    payload = entity.underlay
    path = _resolve_underlay_path(deps, doc_id, payload.file_path)
    try:
        service = _asset_service(deps)
        if path.suffix.lower() == ".pdf":
            content, width, height, _pages = await _with_dwg_slot(
                deps,
                lambda: asyncio.get_running_loop().run_in_executor(
                    _executor(deps),
                    service.render_pdf,
                    path,
                    path.stat().st_mtime_ns,
                    payload.page_name,
                    144,
                ),
            )
        else:
            content, width, height = await _with_dwg_slot(
                deps,
                lambda: asyncio.get_running_loop().run_in_executor(
                    _executor(deps),
                    service.render_image,
                    path,
                    path.stat().st_mtime_ns,
                    144,
                ),
            )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Underlay render failed") from exc
    etag = '"' + hashlib.sha256(content).hexdigest()[:32] + '"'
    headers = {
        "Cache-Control": "private, max-age=3600",
        "ETag": etag,
        "X-DDS-Page-Width": f"{width:.6f}",
        "X-DDS-Page-Height": f"{height:.6f}",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=content, media_type="image/png", headers=headers)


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


@router.get("/documents/{doc_id}/dwg/bootstrap")
async def dwg_bootstrap(
    doc_id: str,
    layout: str = Query(default="auto", min_length=1, max_length=128),
    limit: int = Query(default=50_000, ge=100, le=200_000),
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    scene = await _with_dwg_slot(deps, lambda: _extract_layout(deps, doc_id, layout, file_id))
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
    filtered, truncated = service.query(scene, effective_layout, None, limit)
    payload = filtered.to_payload() or {}
    payload["doc_id"] = doc_id
    raw_stats = payload.get("stats")
    stats: dict[str, Any] = raw_stats if isinstance(raw_stats, dict) else {}
    payload["truncated"] = bool(
        truncated
        or stats.get("truncated_entities")
        or stats.get("viewport_truncated")
        or len(filtered.entities) < len(scene.entities)
    )
    return payload


@router.get("/documents/{doc_id}/dwg/meta")
async def dwg_meta(
    doc_id: str,
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    meta_extractor = getattr(deps, "dwg_meta_extractor", None)
    if meta_extractor is None:
        raise HTTPException(status_code=503, detail="DWG meta недоступен.")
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
        raise HTTPException(status_code=504, detail="DWG meta timeout") from exc
    except DwgExtractorError as exc:
        text = str(exc).lower()
        if "timed out" in text:
            raise HTTPException(status_code=504, detail="DWG meta timeout") from exc
        if "exceeds viewer size limit" in text:
            raise HTTPException(status_code=413, detail="DWG file is too large") from exc
        raise HTTPException(status_code=500, detail="DWG meta failed") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="DWG meta failed") from exc
    try:
        validated = validate_meta_payload(payload)
    except DwgArtifactContractError as exc:
        raise HTTPException(status_code=500, detail="DWG meta invalid") from exc
    return {**validated, "doc_id": doc_id}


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
    file_id: int | None = Query(default=None, ge=1),
    *,
    deps: DocumentDepsDep,
) -> dict:
    scene = await _with_dwg_slot(deps, lambda: _extract_layout(deps, doc_id, layout, file_id))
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
    payload = dict(payload)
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
        raise HTTPException(status_code=404, detail=f"Layout не найден: {layout}") from exc
    except DwgSceneContractError as exc:
        raise HTTPException(status_code=500, detail="DWG scene contract violation") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid DWG tile request") from exc
    payload = dict(payload)
    payload.update({"doc_id": doc_id, "tile": {"z": z, "x": x, "y": y}, "truncated": truncated})
    return payload
