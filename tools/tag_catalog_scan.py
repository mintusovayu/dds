"""Builds a read-only catalog of standard equipment/cabinet/building tags."""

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
    r"(?<![\w-])("
    r"\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?"
    r"|\d{4}[A-Z]{2,6}\d{4}(?:-[A-Z0-9]{1,4})?"
    r")(?![\w-])"
)
HEADER = re.compile(
    r"(?:\bTAG\b[\s\S]{0,300}\bDESCRIPTION\b|"
    r"\bCABLE\s+MARKING\b|\bPANEL\s+SCHEDULE\b|"
    r"\bBUILDING\s+(?:NAME|NO)\b|"
    r"\bEQUIPMENT\b[\s\S]{0,80}\b(?:LIST|TAG|SCHEDULE)\b|"
    r"(?:СПЕЦИФИКАЦИЯ|ПЕРЕЧЕНЬ\s+ОБОРУДОВАНИЯ|КАБЕЛЬНЫЙ\s+ЖУРНАЛ|ОПРОСНЫЙ\s+ЛИСТ))",
    re.I,
)


def _snippet(text: str, start: int, end: int) -> str:
    left = max(0, start - 220)
    right = min(len(text), end + 320)
    return " ".join(text[left:right].split())


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    occurrences: Counter[str] = Counter()
    pages: Counter[str] = Counter()
    docs: dict[str, set[str]] = defaultdict(set)
    snippets: dict[str, list[str]] = defaultdict(list)
    header_pages: Counter[str] = Counter()
    header_tags: set[str] = set()
    total_pages = 0
    start = time.time()
    try:
        for doc_id, _page_number, text in con.execute(
            "SELECT doc_id, page_number, text_content FROM page_text"
        ):
            total_pages += 1
            text = text or ""
            matches = list(TAG.finditer(text))
            if not matches:
                continue
            has_header = bool(HEADER.search(text))
            seen: set[str] = set()
            for match in matches:
                tag = match.group(1)
                occurrences[tag] += 1
                if tag not in seen:
                    pages[tag] += 1
                    docs[tag].add(doc_id)
                    seen.add(tag)
                if has_header:
                    header_tags.add(tag)
                if len(snippets[tag]) < 4:
                    snippet = _snippet(text, match.start(), match.end())
                    if snippet not in snippets[tag]:
                        snippets[tag].append(snippet)
            if has_header:
                header_pages[doc_id] += 1
            if total_pages % 200000 == 0:
                print(f"progress {total_pages} elapsed={time.time()-start:.0f}s", flush=True)
    finally:
        con.close()
    rows = []
    for tag, count in occurrences.most_common():
        rows.append(
            {
                "tag": tag,
                "wbs": tag[:4],
                "type": tag[5:].split("-")[0] if tag[4:5] == "-" else tag[4:8],
                "occurrences": count,
                "pages": pages[tag],
                "documents": len(docs[tag]),
                "header_pages": int(tag in header_tags),
                "snippets": snippets[tag],
            }
        )
    (OUT / "tag_catalog.json").write_text(
        json.dumps(
            {
                "total_pages": total_pages,
                "unique_tags": len(rows),
                "tags": rows,
                "elapsed_seconds": round(time.time() - start, 2),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "pages": total_pages,
                "unique_tags": len(rows),
                "top": rows[:20],
                "elapsed": round(time.time() - start, 1),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
