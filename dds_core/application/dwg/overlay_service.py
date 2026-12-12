"""DWG/PDF overlay compatibility check.

The service compares the DWG print boundary with the full PDF page.  It is
deliberately independent from rendering: only LINE/LWPOLYLINE geometry and
the PDF vector page are used, so text and font substitution cannot affect
the result.
"""

from __future__ import annotations

import base64
import math
import struct
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

import pymupdf

HIT_THRESHOLD = 0.80
MAX_SAMPLES = 4000


@dataclass(frozen=True)
class OverlayCheck:
    compatible: bool
    layout: str
    crop: tuple[float, float, float, float] | None
    hit2: float
    reason: str = ""
    mode: str = "page"
    page_rect: tuple[float, float, float, float] | None = None


def _inside_bounds(
    bbox: list[float] | None, bounds: tuple[float, float, float, float] | None
) -> bool:
    if not bbox or len(bbox) < 6 or bounds is None:
        return True
    pad_x = max(1.0, (bounds[2] - bounds[0]) * 0.05)
    pad_y = max(1.0, (bounds[3] - bounds[1]) * 0.05)
    return not (
        bbox[3] < bounds[0] - pad_x
        or bbox[0] > bounds[2] + pad_x
        or bbox[4] < bounds[1] - pad_y
        or bbox[1] > bounds[3] + pad_y
    )


def _layout_limit(scene: dict[str, Any], layout: str) -> float | None:
    for item in scene.get("layouts", []):
        if item.get("name") != layout:
            continue
        width = item.get("paper_width_mm")
        height = item.get("paper_height_mm")
        if isinstance(width, (int, float)) and isinstance(height, (int, float)):
            maximum = max(float(width), float(height))
            if maximum > 0:
                return maximum * 4.0
    return None


def _within_limit(bbox: list[float] | None, limit: float | None) -> bool:
    if not bbox or len(bbox) < 6 or limit is None:
        return True
    return (
        abs(float(bbox[3]) - float(bbox[0])) <= limit
        and abs(float(bbox[4]) - float(bbox[1])) <= limit
    )


def _scene_bounds(scene: dict[str, Any]) -> tuple[float, float, float, float] | None:
    ext = scene.get("extents")
    if not isinstance(ext, list) or len(ext) < 6:
        return None
    values = (float(ext[0]), float(ext[1]), float(ext[3]), float(ext[4]))
    if all(math.isfinite(value) for value in values) and values[2] > values[0] and values[3] > values[1]:
        return values
    return None


def _segments(
    scene: dict[str, Any],
    layout: str,
    bounds: tuple[float, float, float, float] | None = None,
    limit: float | None = None,
) -> list[tuple[float, float, float, float]]:
    out: list[tuple[float, float, float, float]] = []
    point_buffer: list[tuple[float, float]] = []
    raw_buffer = scene.get("point_buffer")
    if isinstance(raw_buffer, str) and raw_buffer:
        try:
            raw = base64.b64decode(raw_buffer)
            point_buffer = [
                struct.unpack_from("<dd", raw, offset)
                for offset in range(0, len(raw), 16)
            ]
        except (ValueError, struct.error):
            point_buffer = []
    for entity in scene.get("entities", []):
        if entity.get("layout") != layout:
            continue
        if not _inside_bounds(entity.get("bbox"), bounds):
            continue
        if not _within_limit(entity.get("bbox"), limit):
            continue
        if entity.get("kind") in {
            "TEXT",
            "MTEXT",
            "ATTRIB",
            "ATTDEF",
            "TABLE",
            "VIEWPORT",
            "HATCH",
            "WIPEOUT",
            "POINT",
        }:
            continue
        geometry = entity.get("geometry") or {}
        points = geometry.get("points") or []
        reference = geometry.get("points_ref")
        if (not points and isinstance(reference, list) and len(reference) == 2
                and all(isinstance(value, int) for value in reference)):
            start, count = reference
            points = [list(value) for value in point_buffer[start:start + count]]
        kind = entity.get("kind")
        if kind in {"LWPOLYLINE", "POLYLINE"} and len(points) >= 2:
            for a, b in pairwise(points + points[:1]):
                out.append((float(a[0]), float(a[1]), float(b[0]), float(b[1])))
        elif kind == "LINE":
            for a, b in pairwise(points):
                out.append((float(a[0]), float(a[1]), float(b[0]), float(b[1])))
    return out


def _pdf_segments(page: pymupdf.Page) -> list[tuple[float, float, float, float]]:
    matrix = page.rotation_matrix
    out: list[tuple[float, float, float, float]] = []

    def point(value: Any) -> tuple[float, float]:
        transformed = pymupdf.Point(float(value.x), float(value.y)) * matrix
        return float(transformed.x), float(transformed.y)

    for drawing in page.get_drawings():
        for item in drawing.get("items", []):
            if item[0] == "l":
                a = point(item[1])
                b = point(item[2])
                out.append((a[0], a[1], b[0], b[1]))
            elif item[0] == "re":
                rect = item[1]
                a = point(pymupdf.Point(float(rect.x0), float(rect.y0)))
                b = point(pymupdf.Point(float(rect.x1), float(rect.y0)))
                c = point(pymupdf.Point(float(rect.x1), float(rect.y1)))
                d = point(pymupdf.Point(float(rect.x0), float(rect.y1)))
                out.extend(
                    (
                        (a[0], a[1], b[0], b[1]),
                        (b[0], b[1], c[0], c[1]),
                        (c[0], c[1], d[0], d[1]),
                        (d[0], d[1], a[0], a[1]),
                    )
                )
    return out


class _SegmentIndex:
    """Small uniform grid for nearest-segment queries."""

    CELL = 16.0

    def __init__(self, segments: list[tuple[float, float, float, float]]) -> None:
        self.buckets: dict[tuple[int, int], list[tuple[float, float, float, float]]] = {}
        for segment in segments:
            x1, y1, x2, y2 = segment
            left = math.floor(min(x1, x2) / self.CELL)
            right = math.floor(max(x1, x2) / self.CELL)
            top = math.floor(min(y1, y2) / self.CELL)
            bottom = math.floor(max(y1, y2) / self.CELL)
            for x in range(left, right + 1):
                for y in range(top, bottom + 1):
                    self.buckets.setdefault((x, y), []).append(segment)

    def nearest(self, px: float, py: float) -> float:
        cx = math.floor(px / self.CELL)
        cy = math.floor(py / self.CELL)
        best = 999.0
        # A segment can be up to 2 pt away; the neighbouring cells are enough.
        for x in range(cx - 1, cx + 2):
            for y in range(cy - 1, cy + 2):
                for segment in self.buckets.get((x, y), ()):
                    distance = _point_segment_distance(px, py, segment)
                    if distance < best:
                        best = distance
                        if best <= 0.0:
                            return best
        return best


def _point_segment_distance(px: float, py: float, seg: tuple[float, float, float, float]) -> float:
    x1, y1, x2, y2 = seg
    dx = x2 - x1
    dy = y2 - y1
    length = dx * dx + dy * dy
    if length <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _score(
    segments: Iterable[tuple[float, float, float, float]],
    source: tuple[float, float, float, float],
    page: tuple[float, float],
    pdf_index: _SegmentIndex,
) -> tuple[float, float]:
    sx = page[0] / max(1e-9, source[2] - source[0])
    sy = page[1] / max(1e-9, source[3] - source[1])
    samples: list[tuple[float, float]] = []
    for x1, y1, x2, y2 in segments:
        steps = max(1, min(8, int(max(abs(x2 - x1), abs(y2 - y1)))))
        for index in range(steps + 1):
            x = x1 + (x2 - x1) * index / steps
            y = y1 + (y2 - y1) * index / steps
            samples.append(((x - source[0]) * sx, page[1] - (y - source[1]) * sy))
            if len(samples) >= MAX_SAMPLES:
                break
        if len(samples) >= MAX_SAMPLES:
            break
    if not samples:
        return 0.0, 999.0
    distances = []
    for px, py in samples:
        distances.append(pdf_index.nearest(px, py))
    distances.sort()
    hit = sum(1 for value in distances if value <= 2.0) / len(distances)
    median = distances[len(distances) // 2]
    return hit, median


def _frame_candidate(
    scene: dict[str, Any],
    layout: str,
    bounds: tuple[float, float, float, float] | None = None,
    limit: float | None = None,
) -> tuple[float, float, float, float] | None:
    candidates = []
    for entity in scene.get("entities", []):
        if entity.get("layout") != layout:
            continue
        if not _inside_bounds(entity.get("bbox"), bounds):
            continue
        if not _within_limit(entity.get("bbox"), limit):
            continue
        geometry = entity.get("geometry") or {}
        points = geometry.get("points") or []
        if entity.get("kind") not in {"LWPOLYLINE", "POLYLINE"} or len(points) < 4:
            continue
        if not (geometry.get("closed") or points[0] == points[-1]):
            continue
        bbox = entity.get("bbox")
        if not bbox or len(bbox) < 6:
            continue
        candidates.append((float(bbox[0]), float(bbox[1]), float(bbox[3]), float(bbox[4])))
    return max(candidates, key=lambda b: (b[2] - b[0]) * (b[3] - b[1])) if candidates else None


def _score_frame(
    segments: Iterable[tuple[float, float, float, float]],
    source: tuple[float, float, float, float],
    target: tuple[float, float, float, float],
    pdf_index: _SegmentIndex,
) -> tuple[float, float]:
    scale = min(
        (target[2] - target[0]) / max(1e-9, source[2] - source[0]),
        (target[3] - target[1]) / max(1e-9, source[3] - source[1]),
    )
    source_cx = (source[0] + source[2]) / 2
    source_cy = (source[1] + source[3]) / 2
    target_cx = (target[0] + target[2]) / 2
    target_cy = (target[1] + target[3]) / 2
    samples: list[tuple[float, float]] = []
    for x1, y1, x2, y2 in segments:
        steps = max(1, min(8, int(max(abs(x2 - x1), abs(y2 - y1)))))
        for index in range(steps + 1):
            x = x1 + (x2 - x1) * index / steps
            y = y1 + (y2 - y1) * index / steps
            samples.append((target_cx + (x - source_cx) * scale,
                            target_cy - (y - source_cy) * scale))
            if len(samples) >= MAX_SAMPLES:
                break
        if len(samples) >= MAX_SAMPLES:
            break
    if not samples:
        return 0.0, 999.0
    distances = [pdf_index.nearest(px, py) for px, py in samples]
    distances.sort()
    hit = sum(1 for value in distances if value <= 2.0) / len(distances)
    return hit, distances[len(distances) // 2]


def _pdf_frame(
    segments: list[tuple[float, float, float, float]],
    page: tuple[float, float],
) -> tuple[float, float, float, float] | None:
    width, height = page
    xs: list[float] = []
    ys: list[float] = []
    for x1, y1, x2, y2 in segments:
        if abs(x1 - x2) < 1.0 and abs(y1 - y2) > height * 0.35:
            x = min(x1, x2)
            if 1.5 < x < width - 1.5:
                xs.append(x)
        if abs(y1 - y2) < 1.0 and abs(x1 - x2) > width * 0.35:
            y = min(y1, y2)
            if 1.5 < y < height - 1.5:
                ys.append(y)
    if len(xs) >= 2 and len(ys) >= 2:
        frame = (min(xs), min(ys), max(xs), max(ys))
        if frame[2] - frame[0] > width * 0.35 and frame[3] - frame[1] > height * 0.35:
            return frame
    return None


def check_overlay(
    scene: dict[str, Any], pdf_path: Path, page_number: int, layout: str
) -> OverlayCheck:
    """Return whether ``layout`` can be placed on the PDF page."""
    try:
        with pymupdf.open(str(pdf_path)) as document:
            if page_number < 0 or page_number >= len(document):
                return OverlayCheck(False, layout, None, 0.0, "PDF page not found")
            page = document[page_number]
            page_size = (float(page.rect.width), float(page.rect.height))
            pdf_segments = _pdf_segments(page)
    except (OSError, RuntimeError, ValueError):
        return OverlayCheck(False, layout, None, 0.0, "PDF is not available")

    if layout == "auto":
        candidates = []
        for item in scene.get("entities", []):
            name = item.get("layout")
            if name:
                candidates.append(str(name))
        counts: dict[str, int] = {}
        for name in candidates:
            counts[name] = counts.get(name, 0) + 1
        if counts:
            layout = max(counts, key=lambda name: counts[name])
    bounds = _scene_bounds(scene)
    limit = _layout_limit(scene, layout)
    segments = _segments(scene, layout, bounds, limit)
    if not segments:
        return OverlayCheck(False, layout, None, 0.0, "DWG geometry is empty")

    frame = _frame_candidate(scene, layout, bounds, limit)
    if frame is None:
        xs = [value for segment in segments for value in (segment[0], segment[2])]
        ys = [value for segment in segments for value in (segment[1], segment[3])]
        frame = (min(xs), min(ys), max(xs), max(ys))
    if (
        frame[2] - frame[0] > page_size[0] * 20
        or frame[3] - frame[1] > page_size[1] * 20
    ):
        return OverlayCheck(
            False,
            layout,
            None,
            0.0,
            "DWG frame is implausibly large for the PDF page",
        )
    index = _SegmentIndex(pdf_segments)
    page_hit, page_median = _score(segments, frame, page_size, index)
    pdf_frame = _pdf_frame(pdf_segments, page_size)
    if pdf_frame is None:
        pdf_frame = (
            2.5,
            2.5,
            max(2.5, page_size[0] - 2.5),
            max(2.5, page_size[1] - 2.5),
        )
    frame_hit, _ = _score_frame(segments, frame, pdf_frame, index)
    near_page = (
        2.5,
        2.5,
        max(2.5, page_size[0] - 2.5),
        max(2.5, page_size[1] - 2.5),
    )
    near_hit, _ = _score_frame(segments, frame, near_page, index)
    if near_hit > frame_hit:
        pdf_frame = near_page
        frame_hit = near_hit
    # Find the actual PDF print inset (typically 0..8 pt) when the page
    # has no vector border outside the inner frame.
    for margin in (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 8.0):
        candidate = (
            margin,
            margin,
            max(margin, page_size[0] - margin),
            max(margin, page_size[1] - margin),
        )
        candidate_hit, _ = _score_frame(segments, frame, candidate, index)
        if candidate_hit > frame_hit:
            pdf_frame = candidate
            frame_hit = candidate_hit
    use_frame = frame_hit > page_hit
    hit = max(page_hit, frame_hit)
    compatible = hit >= HIT_THRESHOLD
    reason = "" if compatible else f"hit2={hit:.3f}, median={page_median:.1f}pt"
    page_rect = frame
    mode = "page"
    if use_frame and pdf_frame is not None:
        mode = "frame"
        scale = min(
            (pdf_frame[2] - pdf_frame[0]) / max(1e-9, frame[2] - frame[0]),
            (pdf_frame[3] - pdf_frame[1]) / max(1e-9, frame[3] - frame[1]),
        )
        source_cx = (frame[0] + frame[2]) / 2
        source_cy = (frame[1] + frame[3]) / 2
        target_cx = (pdf_frame[0] + pdf_frame[2]) / 2
        target_cy = (pdf_frame[1] + pdf_frame[3]) / 2
        page_rect = (
            source_cx + (0.0 - target_cx) / scale,
            source_cy + (target_cy - page_size[1]) / scale,
            source_cx + (page_size[0] - target_cx) / scale,
            source_cy + target_cy / scale,
        )
    return OverlayCheck(
        compatible,
        layout,
        frame if compatible else None,
        hit,
        reason,
        mode,
        page_rect if compatible else None,
    )
