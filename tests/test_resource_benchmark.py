"""Resource benchmark tool contract (non-destructive, synthetic PDF)."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from tools.resource_benchmark import benchmark


def test_resource_benchmark_reports_same_output(tmp_path: Path) -> None:
    path = tmp_path / "sample.pdf"
    document = pymupdf.open()
    for _ in range(2):
        page = document.new_page()
        page.insert_text((72, 72), "resource benchmark")
    document.save(path)
    document.close()
    result = benchmark(str(path), pages=2, dpi=72, workers=2)
    assert result["rendered_pages"] == 2
    assert result["sequential_seconds"] >= 0
    assert result["concurrent_seconds"] >= 0
    assert result["speedup"] is not None
    assert result["rss_mb"] is None or result["rss_mb"] > 0
