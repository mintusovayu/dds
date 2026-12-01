"""Исследование стабильности и скорости рендера/подсветки страниц."""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import statistics
import struct
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.highlights_service import HighlightsService
from dds_core.application.render_cache import PageRenderCache
from dds_core.domain import config
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(len(ordered) * p)))
    return ordered[index]


def _stats(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"n": 0, "p50": None, "p95": None, "p99": None, "max": None, "mean": None}
    return {
        "n": len(values),
        "p50": round(statistics.median(values), 2),
        "p95": round(_percentile(values, 0.95) or 0, 2),
        "p99": round(_percentile(values, 0.99) or 0, 2),
        "max": round(max(values), 2),
        "mean": round(statistics.fmean(values), 2),
    }


def _png_size(data: bytes) -> tuple[int, int] | None:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    if data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="dds_reliability.db")
    parser.add_argument("--rd", default="/run/media/amin/Shared/РД")
    parser.add_argument("--sample", type=int, default=600)
    parser.add_argument("--seed", type=int, default=20261117)
    parser.add_argument("--output", default="reports/render_stability.json")
    args = parser.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    docs = conn.execute(
        "SELECT file_path, page_count FROM documents WHERE page_count > 0"
    ).fetchall()
    conn.close()
    pages = [(str(path), page) for path, count in docs for page in range(int(count))]
    rng = random.Random(args.seed)
    sample = rng.sample(pages, min(args.sample, len(pages)))

    extractor = PyMuPDFTextExtractor()
    highlights = HighlightsService()
    cache = PageRenderCache(max_entries=32, max_bytes=config.RENDER_CACHE_MAX_BYTES)
    render_ms: dict[int, list[float]] = {72: [], 150: [], 300: []}
    open_ms: dict[int, list[float]] = {72: [], 150: [], 300: []}
    png_bytes: dict[int, list[int]] = {72: [], 150: [], 300: []}
    failures: dict[int, list[str]] = {72: [], 150: [], 300: []}
    dim_mismatch: dict[int, int] = {72: 0, 150: 0, 300: 0}
    effective_dpi_pages = 0
    missing = 0
    rotations: Counter[int] = Counter()
    confidence: Counter[str] = Counter()
    index_ms: list[float] = []
    hl_ms: list[float] = []
    hl_boxes = 0
    bad_boxes = 0
    nonzero_rotation = 0
    rotation_applied = 0
    png_blank_like = 0
    checked = 0
    cache_key: tuple[str, int, int] = ("", 0, 300)
    root = Path(args.rd)

    for rel, page_number in sample:
        path = root / rel
        if not path.is_file():
            missing += 1
            continue
        checked += 1
        cache_key = (str(path), page_number, 300)
        started = time.monotonic()
        try:
            document = extractor.open_document(str(path))
            try:
                index = document.build_word_index(page_number)
            finally:
                document.close()
            index_ms.append((time.monotonic() - started) * 1000)
        except Exception as e:
            failures[300].append(f"index:{type(e).__name__}:{e}")
            continue

        rotations[index.rotation] += 1
        if index.rotation:
            nonzero_rotation += 1

        terms = []
        seen = set()
        for entries in index.by_normalized.values():
            for entry in entries:
                term = entry.original.strip()
                if len(term) >= 4 and term.lower() not in seen:
                    seen.add(term.lower())
                    terms.append(term)
                if len(terms) >= 3:
                    break
            if len(terms) >= 3:
                break
        if terms:
            started = time.monotonic()
            boxes, applied, conf = highlights.search_highlights(index, terms)
            hl_ms.append((time.monotonic() - started) * 1000)
            confidence[conf] += 1
            hl_boxes += len(boxes)
            bad_boxes += sum(
                1
                for box in boxes
                if not (0 <= box.x <= 1 and 0 <= box.y <= 1 and 0 <= box.w <= 1 and 0 <= box.h <= 1)
            )
            if index.rotation and applied:
                rotation_applied += 1

        for dpi in (72, 150, 300):
            started = time.monotonic()
            try:
                document = extractor.open_document(str(path))
                open_elapsed = (time.monotonic() - started) * 1000
                try:
                    png = document.render_page(page_number, dpi=dpi)
                finally:
                    document.close()
            except Exception as e:
                failures[dpi].append(f"{type(e).__name__}:{e}")
                continue
            render_ms[dpi].append((time.monotonic() - started) * 1000)
            open_ms[dpi].append(open_elapsed)
            png_bytes[dpi].append(len(png))
            dimensions = _png_size(png)
            expected = (
                round(index.page_width * dpi / 72),
                round(index.page_height * dpi / 72),
            )
            if dimensions is None:
                dim_mismatch[dpi] += 1
            elif abs(dimensions[0] - expected[0]) > 1 or abs(dimensions[1] - expected[1]) > 1:
                dim_mismatch[dpi] += 1
                effective_dpi_pages += 1
            if len(png) < 5000:
                png_blank_like += 1
            if dpi == 300:
                cache.put((str(path), page_number, dpi), png)

    if not cache.get(cache_key):
        cache_key = ("", 0, 300)
    cache_started = time.monotonic()
    for _ in range(1000):
        cache.get(cache_key)
    cache_get_ms = (time.monotonic() - cache_started) * 1000 / 1000

    result = {
        "sample_requested": args.sample,
        "sample_total_pages": len(pages),
        "sample_checked": checked,
        "missing_files": missing,
        "failures": {str(k): v[:20] for k, v in failures.items()},
        "failure_counts": {str(k): len(v) for k, v in failures.items()},
        "render_ms": {str(k): _stats(v) for k, v in render_ms.items()},
        "index_ms": _stats(index_ms),
        "open_ms": {str(k): _stats(v) for k, v in open_ms.items()},
        "png_bytes": {
            str(k): {
                "mean": round(statistics.fmean(v), 0) if v else None,
                "max": max(v) if v else None,
            }
            for k, v in png_bytes.items()
        },
        "dimension_mismatch": {str(k): v for k, v in dim_mismatch.items()},
        "effective_dpi_pages": effective_dpi_pages,
        "png_blank_like": png_blank_like,
        "rotations": {str(k): v for k, v in rotations.items()},
        "nonzero_rotation": nonzero_rotation,
        "rotation_applied": rotation_applied,
        "confidence": dict(confidence),
        "highlight_ms": _stats(hl_ms),
        "highlight_boxes": hl_boxes,
        "bad_boxes": bad_boxes,
        "cache_get_ms": round(cache_get_ms, 6),
        "cache_entries": len(cache),
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
