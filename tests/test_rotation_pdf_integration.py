"""Интеграция rotation-подсветки с реальным PDF и его рендером."""

from __future__ import annotations

import numpy as np
import pymupdf
import pytest
from dds_core.application.highlights_service import HighlightsService
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor

_TEXT = "TAG"


def _make_pdf(path, rotation: int) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=300, height=200)
    page.insert_text((20, 30), _TEXT, fontsize=20)
    page.set_rotation(rotation)
    doc.save(str(path))
    doc.close()


def _rendered_bbox(path) -> tuple[float, float, float, float]:
    doc = pymupdf.open(str(path))
    page = doc[0]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
    mask = (arr[:, :, :3] < 245).any(axis=2)
    ys, xs = np.where(mask)
    doc.close()
    return (
        float(xs.min()),
        float(ys.min()),
        float(xs.max() + 1),
        float(ys.max() + 1),
    )


@pytest.mark.parametrize(
    ("rotation", "confidence"),
    [(0, "none"), (90, "rotation"), (180, "rotation"), (270, "rotation")],
)
def test_highlight_matches_rendered_text_position(tmp_path, rotation: int, confidence: str) -> None:
    path = tmp_path / f"rotation-{rotation}.pdf"
    _make_pdf(path, rotation)

    extractor = PyMuPDFTextExtractor()
    document = extractor.open_document(str(path))
    try:
        index = document.build_word_index(0)
    finally:
        document.close()

    highlights, applied, actual_confidence = HighlightsService().search_highlights(index, [_TEXT])
    assert actual_confidence == confidence
    assert applied is (rotation != 0)
    assert len(highlights) == 1

    h = highlights[0]
    px0 = h.x * index.page_width
    py0 = h.y * index.page_height
    px1 = (h.x + h.w) * index.page_width
    py1 = (h.y + h.h) * index.page_height
    rx0, ry0, rx1, ry1 = _rendered_bbox(path)

    assert abs((px0 + px1) / 2 - (rx0 + rx1) / 2) < 5.0
    assert abs((py0 + py1) / 2 - (ry0 + ry1) / 2) < 5.0
    assert abs(px1 - px0) > 0
    assert abs(py1 - py0) > 0


def test_manual_false_keeps_unrotated_coordinates_for_real_pdf(tmp_path) -> None:
    path = tmp_path / "rotation-90-manual.pdf"
    _make_pdf(path, 90)
    extractor = PyMuPDFTextExtractor()
    document = extractor.open_document(str(path))
    try:
        index = document.build_word_index(0)
    finally:
        document.close()

    highlights, applied, confidence = HighlightsService().search_highlights(
        index, [_TEXT], apply_transform=False
    )
    assert applied is False
    assert confidence == "manual"
    assert len(highlights) == 1
    # Без rotation-пересчёта используется неразвёрнутая геометрия.
    assert highlights[0].x == pytest.approx(20.0 / 200.0)
