"""Read-only scan of raw page text for tag-like identifiers and table headers."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path

DB = Path("stage4_db_copy.db")
OUT = Path("reports/tag_research")
TAG = re.compile(
    r"(?<![\w-])(?:"
    r"\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?"
    r"|\d{4}[A-Z]{2,6}\d{4}(?:-[A-Z0-9]{1,4})?"
    r"|[A-Z]{2,6}\d{3,5}"
    r")(?![\w-])"
)
HEADERS = {
    "tag_description": re.compile(r"\bTAG\b[\s\S]{0,500}\bDESCRIPTION\b", re.I),
    "cable_schedule": re.compile(r"\bCABLE\b[\s\S]{0,80}\bSCHEDULE\b", re.I),
    "cable_marking": re.compile(r"\bCABLE\s+MARKING\b", re.I),
    "panel_schedule": re.compile(r"\bPANEL\s+SCHEDULE\b", re.I),
    "equipment_list": re.compile(r"\bEQUIPMENT\b[\s\S]{0,80}\b(?:LIST|TAG|SCHEDULE)\b", re.I),
    "bom": re.compile(r"\b(?:BILL\s+OF\s+MATERIALS|BOM)\b", re.I),
    "building": re.compile(r"\bBUILDING\s+(?:NAME|NO)\b", re.I),
    "legend": re.compile(r"\b(?:LEGEND|ABBREVIATIONS|SYMBOLS)\b", re.I),
    "spec_ru": re.compile(r"(?:СПЕЦИФИКАЦИЯ|ПЕРЕЧЕНЬ\s+ОБОРУДОВАНИЯ|КАБЕЛЬНЫЙ\s+ЖУРНАЛ|ОПРОСНЫЙ\s+ЛИСТ)", re.I),
    "legend_ru": re.compile(r"(?:УСЛОВНЫЕ\s+ОБОЗНАЧЕНИЯ|СОКРАЩЕНИЯ|ЛЕГЕНДА)", re.I),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    tag_counts: Counter[str] = Counter()
    tag_pages: Counter[str] = Counter()
    headers: Counter[str] = Counter()
    samples: dict[str, list[dict[str, object]]] = defaultdict(list)
    pages = 0
    tagged_pages = 0
    start = time.time()
    try:
        for doc_id, page_number, text in con.execute(
            "SELECT doc_id, page_number, text_content FROM page_text"
        ):
            pages += 1
            text = text or ""
            found = TAG.findall(text)
            if found:
                tagged_pages += 1
                for tag in set(found):
                    tag_pages[tag] += 1
                for tag in found:
                    tag_counts[tag] += 1
            for name, regex in HEADERS.items():
                if regex.search(text):
                    headers[name] += 1
                    if len(samples[name]) < 5:
                        samples[name].append(
                            {
                                "doc_id": doc_id,
                                "page": page_number,
                                "text": text[:1200],
                            }
                        )
            if pages % 200000 == 0:
                print(f"progress {pages} elapsed={time.time()-start:.1f}s", flush=True)
    finally:
        con.close()
    top = [
        {"tag": tag, "occurrences": count, "pages": tag_pages[tag]}
        for tag, count in tag_counts.most_common(1000)
    ]
    (OUT / "tag_surface.json").write_text(
        json.dumps(
            {
                "pages": pages,
                "tagged_pages": tagged_pages,
                "unique_tags": len(tag_counts),
                "headers": dict(headers),
                "top_tags": top,
                "samples": samples,
                "elapsed_seconds": round(time.time() - start, 2),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps({"pages": pages, "tagged_pages": tagged_pages, "unique_tags": len(tag_counts), "headers": dict(headers), "elapsed": round(time.time()-start, 1)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
