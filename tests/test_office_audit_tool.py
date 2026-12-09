"""Office preview audit tool."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from tools.office_preview_audit import audit


def test_audit_collects_docx_and_xlsx(tmp_path: Path) -> None:
    root = tmp_path / "corpus"
    root.mkdir()
    doc = Document()
    doc.add_paragraph("AUDIT")
    doc.save(root / "a.docx")
    from openpyxl import Workbook

    wb = Workbook()
    wb.active["A1"] = "AUDIT"
    wb.save(root / "b.xlsx")
    rows = audit(root, tmp_path / "out")
    assert len(rows) == 2
    assert all(row["ok"] for row in rows)
    assert (tmp_path / "out" / "metrics.json").is_file()


def test_compare_baseline_reports_changes(tmp_path: Path) -> None:
    import json

    from tools.office_preview_audit import compare_baseline

    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"a.docx": "1", "b.xlsx": "2"}), encoding="utf-8")
    assert compare_baseline({"a.docx": "1", "b.xlsx": "3"}, baseline) == ["b.xlsx"]
    assert compare_baseline({"a.docx": "1", "b.xlsx": "2"}, baseline) == []
