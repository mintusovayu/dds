"""Анализ соответствия блоков TQR и coordinate-layout извлечения."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.tqr_resolution_extractor import (
    _AS_RE,
    _CUSTOMER_RE,
    TqrResolutionExtractor,
)
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower()


def _heading_boxes(
    words: list[tuple[float, float, float, float, str]],
    regex: re.Pattern[str],
) -> list[dict[str, float]]:
    boxes: list[dict[str, float]] = []
    for word in words:
        if regex.search(word[4]):
            boxes.append({"x0": word[0], "y0": word[1], "x1": word[2], "y1": word[3]})
    return boxes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--rd", required=True)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--output", default="reports/tqr_layout_analysis.json")
    args = parser.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows = conn.execute(
        """SELECT d.doc_id,d.file_path,r.customer_resolution,r.as_resolution,r.source
           FROM documents d JOIN tqr_resolutions r ON r.doc_id=d.doc_id
           WHERE upper(d.file_path) LIKE '%TQR%'
           ORDER BY d.file_path"""
    ).fetchall()
    root = Path(args.rd).resolve()
    extractor = PyMuPDFTextExtractor()
    layout_extractor = TqrResolutionExtractor()
    stats: Counter[str] = Counter()
    geometry: Counter[str] = Counter()
    samples: list[dict[str, Any]] = []
    processed = 0
    try:
        for doc_id, file_path, stored_c, stored_a, source in rows:
            pages = conn.execute(
                "SELECT page_number,text_content FROM page_text WHERE doc_id=? ORDER BY page_number",
                (doc_id,),
            ).fetchall()
            heading_pages = [
                int(p) for p, text in pages if _CUSTOMER_RE.search(text) or _AS_RE.search(text)
            ]
            if not heading_pages:
                stats["no_heading"] += 1
                continue
            path = (root / str(file_path)).resolve()
            if not path.is_file():
                stats["missing_pdf"] += 1
                continue
            try:
                document = extractor.open_document(str(path))
            except Exception:
                stats["open_error"] += 1
                continue
            try:
                page_words = []
                all_words = []
                for page_index in range(document.page_count()):
                    words = document.get_page_words(page_index)
                    page_words.append(words)
                    if page_index in heading_pages:
                        all_words.extend(words)
                customer_boxes = _heading_boxes(all_words, _CUSTOMER_RE)
                as_boxes = _heading_boxes(all_words, _AS_RE)
                if customer_boxes and as_boxes:
                    stats["both_headings_pdf"] += 1
                    if customer_boxes[0]["x0"] < as_boxes[0]["x0"]:
                        geometry["customer_left_of_as"] += 1
                    else:
                        geometry["as_not_right"] += 1
                elif customer_boxes:
                    stats["customer_heading_only_pdf"] += 1
                elif as_boxes:
                    stats["as_heading_only_pdf"] += 1
                layout = layout_extractor.extract_layout(page_words)
            except Exception:
                stats["layout_error"] += 1
                continue
            finally:
                document.close()
            lc = str(layout.get("customer_resolution") or "")
            la = str(layout.get("as_resolution") or "")
            stats["layout_any"] += 1 if (lc or la) else 0
            stats["layout_customer"] += 1 if lc else 0
            stats["layout_as"] += 1 if la else 0
            stats["stored_customer"] += 1 if stored_c else 0
            stats["stored_as"] += 1 if stored_a else 0
            if lc and stored_c and _norm(lc) in _norm(stored_c):
                stats["layout_c_in_stored"] += 1
            if la and stored_a and _norm(la) in _norm(stored_a):
                stats["layout_a_in_stored"] += 1
            if lc and stored_c and _norm(stored_c) in _norm(lc):
                stats["stored_c_in_layout"] += 1
            if la and stored_a and _norm(stored_a) in _norm(la):
                stats["stored_a_in_layout"] += 1
            if lc and not stored_c:
                stats["layout_c_recovers_empty_stored"] += 1
            if la and not stored_a:
                stats["layout_a_recovers_empty_stored"] += 1
            if len(samples) < 30:
                samples.append(
                    {
                        "path": file_path,
                        "source": source,
                        "heading_pages": heading_pages,
                        "layout_customer": lc[:500],
                        "layout_as": la[:500],
                        "stored_customer": str(stored_c or "")[:500],
                        "stored_as": str(stored_a or "")[:500],
                    }
                )
            processed += 1
            if args.limit and processed >= args.limit:
                break
        report = {
            "total": len(rows),
            "processed_heading_pdf": processed,
            "stats": dict(stats),
            "geometry": dict(geometry),
            "samples": samples,
        }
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
