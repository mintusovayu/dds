"""PyMuPDF-backed DWG underlay renderer."""

from __future__ import annotations

from functools import lru_cache

_MAX_PIXELS = 16_000_000
_MAX_DIMENSION = 8_000


def _check_page_budget(page: object, dpi: int) -> None:
    rect = getattr(page, "rect", None)
    if rect is None:
        return
    width = float(getattr(rect, "width", 0)) * int(dpi) / 72.0
    height = float(getattr(rect, "height", 0)) * int(dpi) / 72.0
    if width <= 0 or height <= 0:
        raise ValueError("underlay page has no area")
    if width > _MAX_DIMENSION or height > _MAX_DIMENSION or width * height > _MAX_PIXELS:
        raise ValueError("underlay render budget exceeded before rasterization")


def _check_pixmap(pixmap: object) -> None:
    width = int(getattr(pixmap, "width", 0))
    height = int(getattr(pixmap, "height", 0))
    if width <= 0 or height <= 0:
        raise ValueError("underlay image has no pixels")
    if width > _MAX_DIMENSION or height > _MAX_DIMENSION:
        raise ValueError("underlay image dimensions exceed limit")
    if width * height > _MAX_PIXELS:
        raise ValueError("underlay image pixel budget exceeded")


class PdfAssetRenderer:
    """Render PDF pages/TIFF images with bounded pixels."""

    def render_tiff(self, content: bytes) -> bytes:
        import fitz

        document = fitz.open(stream=content, filetype="tiff")
        try:
            if document.page_count <= 0:
                raise ValueError("TIFF has no pages")
            pixmap = document[0].get_pixmap(alpha=False)
            _check_pixmap(pixmap)
            return pixmap.tobytes("png")
        finally:
            document.close()

    def render_pdf(
        self, path: str, mtime_ns: int, page_name: str, dpi: int
    ) -> tuple[bytes, float, float, int]:
        return _render_pdf_cached(path, mtime_ns, page_name, dpi)

    def render_image(self, path: str, mtime_ns: int, dpi: int) -> tuple[bytes, float, float]:
        return _render_image_cached(path, mtime_ns, dpi)


@lru_cache(maxsize=8)
def _render_image_cached(path: str, mtime_ns: int, dpi: int) -> tuple[bytes, float, float]:
    del mtime_ns
    import fitz

    document = fitz.open(path)
    try:
        if document.page_count <= 0:
            raise ValueError("image has no pages")
        page = document[0]
        render_dpi = min(int(dpi), 300)
        _check_page_budget(page, render_dpi)
        pixmap = page.get_pixmap(dpi=render_dpi, alpha=False)
        _check_pixmap(pixmap)
        return pixmap.tobytes("png"), float(page.rect.width), float(page.rect.height)
    finally:
        document.close()


@lru_cache(maxsize=8)
def _render_pdf_cached(
    path: str, mtime_ns: int, page_name: str, dpi: int
) -> tuple[bytes, float, float, int]:
    del mtime_ns
    import fitz

    document = fitz.open(path)
    try:
        if document.page_count <= 0:
            raise ValueError("PDF has no pages")
        if document.page_count > 500:
            raise ValueError("PDF has too many pages")
        page = None
        if page_name:
            for candidate in document:
                label = candidate.get_label() or ""
                if label == page_name or str(candidate.number + 1) == page_name:
                    page = candidate
                    break
        if page is None:
            page = document[0]
        render_dpi = min(int(dpi), 144)
        _check_page_budget(page, render_dpi)
        pixmap = page.get_pixmap(dpi=render_dpi, alpha=False)
        _check_pixmap(pixmap)
        return (
            pixmap.tobytes("png"),
            float(page.rect.width),
            float(page.rect.height),
            int(document.page_count),
        )
    finally:
        document.close()
