"""Focused coverage for DWG asset routes."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import dds_web.routers.dwg  # noqa: F401 - initialize router graph
import pytest
from dds_web.routers import dwg_assets
from fastapi import HTTPException
from starlette.requests import Request


def _request(headers=None) -> Request:
    return Request({"type": "http", "headers": headers or []})


def _deps(**kwargs):
    base = {"api_executor": ThreadPoolExecutor(max_workers=1), "dwg_semaphore": None}
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_plotstyles_branches() -> None:
    with pytest.raises(HTTPException):
        asyncio.run(dwg_assets.dwg_plotstyles(deps=_deps(plot_style_service=None)))
    service = SimpleNamespace(load=lambda: {"available": False})
    with pytest.raises(HTTPException):
        asyncio.run(dwg_assets.dwg_plotstyles(deps=_deps(plot_style_service=service)))
    service = SimpleNamespace(load=lambda: {"available": True, "styles": ["a"]})
    payload = asyncio.run(dwg_assets.dwg_plotstyles(deps=_deps(plot_style_service=service)))
    assert payload["available"] is True


def test_metrics_without_metrics_is_empty() -> None:
    deps = _deps(dwg_scene_service=SimpleNamespace(metrics=None))
    assert asyncio.run(dwg_assets.dwg_metrics(deps=deps)) == {}


def test_pdf_pair_without_extents_and_http_error(monkeypatch) -> None:
    scene = SimpleNamespace(extents=None)

    async def slot(_deps, factory):
        return await factory()

    monkeypatch.setattr(dwg_assets, "_with_dwg_slot", slot)
    async def extract(*_a, **_k):
        return scene

    monkeypatch.setattr(dwg_assets, "_extract_layout", extract)
    payload = asyncio.run(dwg_assets.dwg_pdf_pair("doc", deps=_deps()))
    assert payload["available"] is False

    async def raise_slot(_deps, _factory):
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="no dwg")

    monkeypatch.setattr(dwg_assets, "_with_dwg_slot", raise_slot)
    payload = asyncio.run(dwg_assets.dwg_pdf_pair("doc", deps=_deps()))
    assert payload["available"] is False


def test_raster_image_path_and_etag(tmp_path: Path, monkeypatch) -> None:
    image = tmp_path / "a.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\npayload")
    monkeypatch.setattr(dwg_assets, "_resolve_asset_path", lambda *_a, **_k: image)
    response = asyncio.run(
        dwg_assets.dwg_image("doc", _request(), path="a.png", ref=None, deps=_deps())
    )
    assert response.media_type == "image/png"
    etag = response.headers["etag"]
    cached = asyncio.run(
        dwg_assets.dwg_image(
            "doc", _request([(b"if-none-match", etag.encode())]), path="a.png", ref=None, deps=_deps()
        )
    )
    assert cached.status_code == 304


def test_ref_cache_paths(tmp_path: Path, monkeypatch) -> None:
    image = tmp_path / "cached.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\npayload")
    monkeypatch.setenv("DDS_DWG_ASSET_CACHE", str(tmp_path))
    response = asyncio.run(
        dwg_assets.dwg_image("doc", _request(), ref="cached.png", deps=_deps())
    )
    assert response.status_code == 200
    with pytest.raises(HTTPException):
        asyncio.run(
            dwg_assets.dwg_image("doc", _request(), ref="../cached.png", deps=_deps())
        )
    with pytest.raises(HTTPException):
        asyncio.run(
            dwg_assets.dwg_image("doc", _request(), ref="missing.png", deps=_deps())
        )


def test_underlay_image_and_not_found(tmp_path: Path, monkeypatch) -> None:
    image = tmp_path / "u.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\npayload")
    underlay = SimpleNamespace(file_path="u.png", page_name=None)
    entity = SimpleNamespace(handle="h", underlay=underlay)
    scene = SimpleNamespace(entities=[entity], extents=[0, 0, 0, 1, 1, 0])

    async def slot(_deps, factory):
        return await factory()

    async def extract(*_a, **_k):
        return scene

    class AssetService:
        def render_image(self, path, mtime, dpi):
            return b"png", 100.0, 200.0

    monkeypatch.setattr(dwg_assets, "_with_dwg_slot", slot)
    monkeypatch.setattr(dwg_assets, "_extract_layout", extract)
    monkeypatch.setattr(dwg_assets, "_resolve_underlay_path", lambda *_a, **_k: image)
    monkeypatch.setattr(dwg_assets, "_asset_service", lambda _deps: AssetService())
    response = asyncio.run(
        dwg_assets.dwg_underlay("doc", "h", _request(), deps=_deps())
    )
    assert response.media_type == "image/png"
    etag = response.headers["etag"]
    cached = asyncio.run(
        dwg_assets.dwg_underlay(
            "doc", "h", _request([(b"if-none-match", etag.encode())]), deps=_deps()
        )
    )
    assert cached.status_code == 304
    with pytest.raises(HTTPException):
        asyncio.run(dwg_assets.dwg_underlay("doc", "missing", _request(), deps=_deps()))


def test_underlay_pdf_render(tmp_path: Path, monkeypatch) -> None:
    pdf = tmp_path / "u.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    underlay = SimpleNamespace(file_path="u.pdf", page_name="Model")
    scene = SimpleNamespace(
        entities=[SimpleNamespace(handle="h", underlay=underlay)], extents=None
    )

    async def slot(_deps, factory):
        return await factory()

    async def extract(*_a, **_k):
        return scene

    class AssetService:
        def render_pdf(self, path, mtime, page, dpi):
            return b"png", 10.0, 20.0, 1

    monkeypatch.setattr(dwg_assets, "_with_dwg_slot", slot)
    monkeypatch.setattr(dwg_assets, "_extract_layout", extract)
    monkeypatch.setattr(dwg_assets, "_resolve_underlay_path", lambda *_a, **_k: pdf)
    monkeypatch.setattr(dwg_assets, "_asset_service", lambda _deps: AssetService())
    response = asyncio.run(dwg_assets.dwg_underlay("doc", "h", _request(), deps=_deps()))
    assert response.headers["x-dds-page-width"] == "10.000000"


def test_dwg_image_requires_path_or_ref() -> None:
    with pytest.raises(HTTPException):
        asyncio.run(dwg_assets.dwg_image("doc", _request(), path=None, ref=None, deps=_deps()))


def test_metrics_snapshot() -> None:
    class Metrics:
        def snapshot(self):
            return {"tiles": 1}

    deps = _deps(dwg_scene_service=SimpleNamespace(metrics=Metrics()))
    assert asyncio.run(dwg_assets.dwg_metrics(deps=deps)) == {"tiles": 1}


def test_pdf_pair_available(monkeypatch) -> None:
    scene = SimpleNamespace(extents=[0, 0, 0, 10, 20, 0])

    async def slot(_deps, factory):
        return await factory()

    async def extract(*_a, **_k):
        return scene

    monkeypatch.setattr(dwg_assets, "_with_dwg_slot", slot)
    monkeypatch.setattr(dwg_assets, "_extract_layout", extract)
    payload = asyncio.run(dwg_assets.dwg_pdf_pair("doc", deps=_deps()))
    assert payload["available"] is True
    assert payload["bounds"] == [0, 0, 0, 10, 20, 0]


def test_plotstyles_load_failure() -> None:
    class Broken:
        def load(self):
            raise RuntimeError("broken")

    with pytest.raises(HTTPException):
        asyncio.run(dwg_assets.dwg_plotstyles(deps=_deps(plot_style_service=Broken())))
