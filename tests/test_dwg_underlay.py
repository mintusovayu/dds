"""PDF underlay path safety and rendering helpers."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_core.application.dwg.asset_service import DwgAssetService
from dds_core.infrastructure.dwg_asset_renderer import PdfAssetRenderer
from dds_web.routers.dwg import _resolve_underlay_path
from fastapi import HTTPException

fitz = pytest.importorskip("fitz")


def _pdf(path: Path, label: str = "1") -> Path:
    document = fitz.open()
    page = document.new_page(width=200, height=100)
    page.insert_text((20, 50), "UNDERLAY")
    document.save(path)
    document.close()
    return path


def _deps(root: Path, host: Path):
    native = root / "drawing.dwg"
    native.write_bytes(b"x")
    return SimpleNamespace(
        rd_directory=str(root),
        native_file_repository=SimpleNamespace(for_doc=lambda _id: ("doc", host.name)),
        dwg_asset_service=DwgAssetService(PdfAssetRenderer()),
    )


def test_underlay_path_must_stay_inside_rd(tmp_path: Path) -> None:
    root = tmp_path / "rd"
    root.mkdir()
    host = root / "drawing.dwg"
    host.write_bytes(b"x")
    pdf = _pdf(root / "underlay.pdf")
    deps = _deps(root, host)
    assert _resolve_underlay_path(deps, "doc", "underlay.pdf") == pdf.resolve()

    outside = tmp_path / "outside.pdf"
    _pdf(outside)
    with pytest.raises(HTTPException) as exc:
        _resolve_underlay_path(deps, "doc", "../outside.pdf")
    assert exc.value.status_code == 404


def test_pdf_page_render_returns_png_and_page_size(tmp_path: Path) -> None:
    pdf = _pdf(tmp_path / "underlay.pdf")
    content, width, height, pages = PdfAssetRenderer().render_pdf(
        str(pdf), pdf.stat().st_mtime_ns, "1", 72
    )
    assert content.startswith(b"\x89PNG")
    assert width == 200.0 and height == 100.0 and pages == 1
