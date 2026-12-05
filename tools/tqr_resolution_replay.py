"""Read-only replay улучшенного извлечения TQR: old vs layout result."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.tqr_resolution_extractor import TqrResolutionExtractor
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor


def _norm(value: str) -> str:
    return " ".join((value or "").split()).lower()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--rd", required=True)
    parser.add_argument("--output", default="reports/tqr_resolution_replay.json")
    args = parser.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows = conn.execute(
        """SELECT d.doc_id,d.file_path,r.customer_resolution,r.as_resolution,r.source
           FROM documents d JOIN tqr_resolutions r ON r.doc_id=d.doc_id
           WHERE upper(d.file_path) LIKE '%TQR%' ORDER BY d.file_path"""
    ).fetchall()
    root = Path(args.rd).resolve()
    extractor = TqrResolutionExtractor()
    pdf = PyMuPDFTextExtractor()
    stats: Counter[str] = Counter()
    samples: list[dict[str, Any]] = []
    try:
        for doc_id, file_path, old_c, old_a, old_source in rows:
            old_c, old_a = str(old_c or ""), str(old_a or "")
            needs_layout = not old_c or extractor.looks_like_form_only(old_c)
            if not needs_layout:
                stats["unchanged_early"] += 1
                continue
            stats["needs_layout"] += 1
            pages = conn.execute(
                "SELECT page_number,text_content FROM page_text WHERE doc_id=? ORDER BY page_number",
                (doc_id,),
            ).fetchall()
            page_text = extractor.extract([str(text) for _, text in pages])
            page_c = str(page_text["customer_resolution"] or "")
            page_a = str(page_text["as_resolution"] or "")
            layout_c = layout_a = ""
            path = (root / str(file_path)).resolve()
            if path.is_file():
                try:
                    document = pdf.open_document(str(path))
                    try:
                        words = [document.get_page_words(i) for i in range(document.page_count())]
                        layout = extractor.extract_layout(words)
                        layout_c = str(layout["customer_resolution"] or "")
                        layout_a = str(layout["as_resolution"] or "")
                        stats["layout_attempted"] += 1
                    finally:
                        document.close()
                except Exception:
                    stats["layout_error"] += 1
            if layout_c:
                new_c, new_a = layout_c, layout_a
            else:
                new_c = page_c
                new_a = page_a or layout_a
            stats["layout_customer"] += 1 if layout_c else 0
            stats["layout_as"] += 1 if layout_a else 0
            if new_c != old_c:
                stats["customer_changed"] += 1
            if new_a != old_a:
                stats["as_changed"] += 1
            if layout_c and not old_c:
                stats["customer_recovered_from_empty"] += 1
            if layout_c and old_c and extractor.looks_like_form_only(old_c):
                stats["customer_replaced_form_only"] += 1
            if _norm(new_c) != _norm(page_c):
                stats["layout_differs_from_page_text"] += 1
            if len(samples) < 40 and (new_c != old_c or new_a != old_a):
                samples.append(
                    {
                        "path": file_path,
                        "source": old_source,
                        "old_customer": old_c[:700],
                        "new_customer": new_c[:700],
                        "old_as": old_a[:700],
                        "new_as": new_a[:700],
                    }
                )
        report = {"total": len(rows), "stats": dict(stats), "samples": samples}
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            json.dumps(
                {k: v for k, v in report.items() if k != "samples"}, ensure_ascii=False, indent=2
            )
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
