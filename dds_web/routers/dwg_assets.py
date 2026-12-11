"""DWG image, underlay, plot-style and pdf-pair asset endpoints."""

from __future__ import annotations

import asyncio
import hashlib

from dds_core.domain.dwg_scene import IPlotStyleService
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from ..api_errors import ApiError
from ..context import DocumentDepsDep
from ..schemas.dwg import DwgMetricsResponse, DwgPayloadResponse, PlotStyleResponse
from .dwg_common import (
    _asset_service,
    _executor,
    _extract_layout,
    _resolve_asset_path,
    _resolve_underlay_path,
    _service,
    _with_dwg_slot,
)

router = APIRouter()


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

        directory = _Path(
            os.environ.get("DDS_DWG_ASSET_CACHE", _Path(tempfile.gettempdir()) / "dds-dwg-assets")
        )
        name = _Path(ref).name
        if name != ref or not name or name.startswith("."):
            raise ApiError(status_code=404, detail="Image not found")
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
            raise ApiError(status_code=404, detail="Image not found") from exc
        if len(content) > 32 * 1024 * 1024:
            raise ApiError(status_code=413, detail="Image is too large")
        etag = '"' + hashlib.sha256(content).hexdigest()[:32] + '"'
        headers = {"Cache-Control": "private, max-age=86400", "ETag": etag}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        suffix = name.lower()
        media = (
            "image/png"
            if suffix.endswith(".png")
            else "image/jpeg"
            if suffix.endswith((".jpg", ".jpeg"))
            else "image/gif"
            if suffix.endswith(".gif")
            else "image/bmp"
            if suffix.endswith(".bmp")
            else "image/x-emf"
            if suffix.endswith(".emf")
            else "image/x-wmf"
        )
        return Response(content=content, media_type=media, headers=headers)
    if path is None:
        raise ApiError(status_code=400, detail="Image path or ref is required")
    resolved = _resolve_asset_path(
        deps,
        doc_id,
        path,
        {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".emf", ".wmf"},
    )
    try:
        content = resolved.read_bytes()
    except OSError as exc:
        raise ApiError(status_code=404, detail="Raster image is not available") from exc
    suffix = resolved.suffix.lower()
    media = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".bmp": "image/bmp",
        ".gif": "image/gif",
        ".tif": "image/png",
        ".tiff": "image/png",
        ".emf": "image/x-emf",
        ".wmf": "image/x-wmf",
    }[suffix]
    if suffix in {".tif", ".tiff"}:
        service = _asset_service(deps)
        try:
            content = await asyncio.get_running_loop().run_in_executor(
                _executor(deps), service.render_tiff, content
            )
        except Exception as exc:
            raise ApiError(status_code=500, detail="TIFF conversion failed") from exc
    etag = '"' + hashlib.sha256(content).hexdigest()[:32] + '"'
    headers = {"Cache-Control": "private, max-age=3600", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=content, media_type=media, headers=headers)


@router.get("/documents/{doc_id}/dwg/pdf-pair", response_model=DwgPayloadResponse)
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
        scene = await _with_dwg_slot(deps, lambda: _extract_layout(deps, doc_id, layout, file_id))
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
        (item for item in scene.entities if item.handle == handle and item.underlay is not None),
        None,
    )
    if entity is None or entity.underlay is None:
        raise ApiError(status_code=404, detail="Underlay not found")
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
        raise ApiError(status_code=500, detail="Underlay render failed") from exc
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


@router.get("/dwg/plotstyles", response_model=PlotStyleResponse)
async def dwg_plotstyles(*, deps: DocumentDepsDep) -> dict:
    service: IPlotStyleService | None = deps.plot_style_service
    if service is None:
        raise ApiError(status_code=404, detail="CTB/STB не настроен.")
    try:
        payload = await asyncio.get_running_loop().run_in_executor(_executor(deps), service.load)
    except Exception as exc:
        raise ApiError(status_code=500, detail="CTB/STB load failed") from exc
    if not payload.get("available"):
        raise ApiError(status_code=404, detail="CTB/STB не настроен.")
    return payload


@router.get("/dwg/metrics", response_model=DwgMetricsResponse)
async def dwg_metrics(*, deps: DocumentDepsDep) -> dict:
    service = _service(deps)
    metrics = getattr(service, "metrics", None)
    return metrics.snapshot() if metrics is not None else {}
