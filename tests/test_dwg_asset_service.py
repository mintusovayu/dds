"""DWG asset path policy and renderer delegation."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_core.application.dwg_asset_service import DwgAssetService


class _Renderer:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def render_pdf(self, path, mtime_ns, page_name, dpi):
        self.calls.append(("pdf", path, mtime_ns, page_name, dpi))
        return b"png", 1.0, 2.0, 3

    def render_tiff(self, content):
        self.calls.append(("tiff", content))
        return b"png"


def _setup(tmp_path: Path) -> tuple[Path, Path, DwgAssetService, _Renderer]:
    rd = tmp_path / "rd"
    rd.mkdir()
    native = rd / "drawing.dwg"
    native.write_bytes(b"x")
    image = rd / "underlay.pdf"
    image.write_bytes(b"pdf")
    renderer = _Renderer()
    return native, image, DwgAssetService(renderer), renderer


def test_relative_asset_is_resolved(tmp_path: Path) -> None:
    native, image, service, _renderer = _setup(tmp_path)
    resolved = service.resolve(
        native_path=native,
        rd_directory=str(native.parent),
        raw="underlay.pdf",
        extensions={".pdf"},
    )
    assert resolved == image.resolve()


def test_outside_asset_is_rejected(tmp_path: Path) -> None:
    native, _image, service, _renderer = _setup(tmp_path)
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"pdf")
    with pytest.raises(FileNotFoundError):
        service.resolve(
            native_path=native,
            rd_directory=str(native.parent),
            raw="../outside.pdf",
            extensions={".pdf"},
        )


def test_empty_and_too_large_assets_are_rejected(tmp_path: Path) -> None:
    native, image, service, _renderer = _setup(tmp_path)
    with pytest.raises(ValueError):
        service.resolve(native_path=native, rd_directory=str(native.parent), raw="", extensions={".pdf"})
    with pytest.raises(ValueError):
        service.resolve(
            native_path=native,
            rd_directory=str(native.parent),
            raw=image.name,
            extensions={".pdf"},
            max_bytes=1,
        )


def test_render_delegation(tmp_path: Path) -> None:
    _native, image, service, renderer = _setup(tmp_path)
    assert service.render_pdf(image, 123, "1")[0] == b"png"
    assert service.render_tiff(b"tiff") == b"png"
    assert [call[0] for call in renderer.calls] == ["pdf", "tiff"]
