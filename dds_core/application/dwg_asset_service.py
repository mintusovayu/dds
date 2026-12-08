"""Application policy for DWG underlay/assets without renderer imports."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol


class IDwgAssetRenderer(Protocol):
    def render_pdf(
        self, path: str, mtime_ns: int, page_name: str, dpi: int
    ) -> tuple[bytes, float, float, int]: ...

    def render_tiff(self, content: bytes) -> bytes: ...

    def render_image(self, path: str, mtime_ns: int, dpi: int) -> tuple[bytes, float, float]: ...


class DwgAssetService:
    """Resolve safe asset paths and delegate raster/PDF rendering."""

    def __init__(self, renderer: IDwgAssetRenderer) -> None:
        self._renderer = renderer

    def resolve(
        self,
        *,
        native_path: Path,
        rd_directory: str,
        raw: str,
        extensions: set[str],
        max_bytes: int = 256 * 1024 * 1024,
    ) -> Path:
        if not raw or "\x00" in raw:
            raise ValueError("asset path is empty")
        host = native_path.resolve()
        roots = [Path(rd_directory).resolve(), host.parent]
        requested = Path(raw)
        candidates = (
            [requested]
            if requested.is_absolute()
            else [host.parent / requested, Path(rd_directory) / requested]
        )
        for candidate in candidates:
            try:
                resolved = candidate.resolve(strict=True)
            except OSError:
                continue
            if resolved.suffix.lower() not in extensions or not resolved.is_file():
                continue
            if resolved.stat().st_size > max_bytes:
                raise ValueError("asset is too large")
            if any(resolved.is_relative_to(root) for root in roots):
                return resolved
        raise FileNotFoundError("asset is not available")

    def render_pdf(
        self, path: Path, mtime_ns: int, page_name: str, dpi: int = 144
    ) -> tuple[bytes, float, float, int]:
        return self._renderer.render_pdf(str(path), mtime_ns, page_name, dpi)

    def render_tiff(self, content: bytes) -> bytes:
        return self._renderer.render_tiff(content)

    def render_image(self, path: Path, mtime_ns: int, dpi: int = 144) -> tuple[bytes, float, float]:
        return self._renderer.render_image(str(path), mtime_ns, dpi)
