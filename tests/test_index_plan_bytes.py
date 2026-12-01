"""Открытие PDF из bytes и fallback на путь."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from dds_core.subprocess_tasks.pdf_workers import build_index_plan_in_subprocess


def _pdf_bytes(tmp_path: Path) -> tuple[Path, bytes]:
    source = pymupdf.open()
    page = source.new_page()
    page.insert_text((72, 72), "BYTES PLAN")
    data = source.tobytes()
    path = tmp_path / "sample.pdf"
    path.write_bytes(data)
    source.close()
    return path, data


def _plan(path: Path, data: bytes | None):
    return build_index_plan_in_subprocess(
        doc_id="doc-1",
        file_path="sample.pdf",
        file_hash="hash",
        file_size=path.stat().st_size,
        last_modified="2026-01-01T00:00:00+00:00",
        abs_file_path=str(path),
        file_bytes=data,
    )


def test_bytes_and_path_plans_match(tmp_path: Path) -> None:
    path, data = _pdf_bytes(tmp_path)
    by_bytes = _plan(path, data)
    by_path = _plan(path, None)
    assert by_bytes.plan is not None
    assert by_path.plan is not None
    assert [p.text for p in by_bytes.plan.pages] == [p.text for p in by_path.plan.pages]


def test_corrupt_bytes_falls_back_to_path(tmp_path: Path) -> None:
    path, data = _pdf_bytes(tmp_path)
    result = _plan(path, data[: len(data) // 2])
    assert result.plan is not None
    assert result.error_code is None
    assert result.plan.pages[0].text
