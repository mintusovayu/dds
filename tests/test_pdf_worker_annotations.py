"""Передача счётчиков аннотаций через subprocess-функцию."""

from __future__ import annotations

from pathlib import Path

import pymupdf
from dds_core.subprocess_tasks.pdf_workers import build_index_plan_in_subprocess


def test_worker_preserves_annotation_count(tmp_path: Path) -> None:
    path = tmp_path / "textless-with-annotation.pdf"
    doc = pymupdf.open()
    try:
        page = doc.new_page()
        annot = page.add_rect_annot(pymupdf.Rect(10, 10, 100, 40))
        annot.set_info(content="Техническое указание без текстового слоя")
        doc.save(path)
    finally:
        doc.close()

    raw = path.read_bytes()
    result = build_index_plan_in_subprocess(
        "doc-1",
        "textless-with-annotation.pdf",
        "hash-1",
        len(raw),
        "",
        str(path),
        raw,
    )
    assert result.plan is not None
    assert result.plan.pages == ()
    assert result.has_annotations is True
    assert result.annotation_count == 1
