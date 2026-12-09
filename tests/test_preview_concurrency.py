"""16 concurrent Office previews."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from docx import Document
from openpyxl import Workbook

from dds_core.application.documents.office_preview_service import OfficePreviewService


def test_16_concurrent_office_previews(tmp_path: Path) -> None:
    paths: list[Path] = []
    for index in range(8):
        doc = Document()
        doc.add_paragraph(f"DOC-{index}")
        path = tmp_path / f"doc-{index}.docx"
        doc.save(path)
        paths.append(path)
        wb = Workbook()
        wb.active["A1"] = f"XLS-{index}"
        path = tmp_path / f"sheet-{index}.xlsx"
        wb.save(path)
        paths.append(path)

    def read(path: Path) -> bool:
        preview = OfficePreviewService().read(path)
        return bool(preview.html or preview.sheets)

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(read, paths))
    assert all(results)
