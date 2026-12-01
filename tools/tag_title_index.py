"""Maps standard tags occurring in document titles / filenames."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

TAG = re.compile(r"(?<![\w-])(?:\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?|\d{4}[A-Z]{2,6}\d{4}(?:-[A-Z0-9]{1,4})?)(?![\w-])")
con = sqlite3.connect("file:stage4_db_copy.db?mode=ro", uri=True)
titles: dict[str, list[str]] = defaultdict(list)
paths: dict[str, list[str]] = defaultdict(list)
for _doc_id, title, path in con.execute("SELECT doc_id, doc_title, file_path FROM documents"):
    for tag in set(TAG.findall(title or "")):
        titles[tag].append(title or "")
    for tag in set(TAG.findall(path or "")):
        paths[tag].append(path or "")
con.close()
out: dict[str, Any] = {
    "tags_in_titles": len(titles),
    "tags_in_paths": len(paths),
    "top": [
        {
            "tag": tag,
            "titles": len(values),
            "samples": values[:3],
        }
        for tag, values in sorted(titles.items(), key=lambda item: len(item[1]), reverse=True)[:500]
    ],
}
Path("reports/tag_research/tag_titles.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"in_titles": len(titles), "in_paths": len(paths)}, ensure_ascii=False))
for row in out["top"][:30]:
    print(row["tag"], row["titles"], row["samples"][0][:140])
