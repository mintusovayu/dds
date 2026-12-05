"""Read-only extraction of cable-schedule rows (research prototype)."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

CABLE = re.compile(r"^[КK]-\d+(?:\.\d+)+[A-ZА-Я]?$")
ENDPOINT = re.compile(r"^[0-9A-ZА-Я][0-9A-ZА-Я._-]*\.[0-9A-ZА-Я._-]+$")
TAG = re.compile(r"\b\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?\b")


def main() -> None:
    con = sqlite3.connect("file:stage4_db_copy.db?mode=ro", uri=True)
    pages = list(
        con.execute(
            "SELECT p.doc_id,p.page_number,p.text_content,d.doc_title,d.file_path "
            "FROM page_text p JOIN documents d ON d.doc_id=p.doc_id "
            "WHERE p.text_content LIKE '%CABLE MARKING%'"
        )
    )
    con.close()
    rows: list[dict[str, object]] = []
    for doc, page, text, title, path in pages:
        lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
        for index, line in enumerate(lines):
            if not CABLE.match(line):
                continue
            window = lines[index + 1:index + 12]
            endpoints = [value for value in window if ENDPOINT.match(value)]
            tags = TAG.findall(" ".join(window))
            if not endpoints:
                continue
            rows.append(
                {
                    "cable": line,
                    "from": endpoints[0],
                    "to": endpoints[1] if len(endpoints) > 1 else "",
                    "endpoint_tags": tags[:4],
                    "doc_id": doc,
                    "page": page,
                    "doc_title": title,
                    "file_path": path,
                }
            )
    Path("reports/tag_research/cable_rows.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"pages": len(pages), "rows": len(rows), "unique_cables": len({r['cable'] for r in rows})}, ensure_ascii=False))
    for row in rows[:10]:
        print(row)


if __name__ == "__main__":
    main()
