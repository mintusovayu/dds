"""Extracts page-level building and parent-equipment relations for top tags."""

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
    r"(?<![\w-])(\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?)(?![\w-])"
)
BUILDING = re.compile(r"^\d{4}-BLD-\d{3,4}$")
PARENT_TYPES = {
    "ERM", "SWG", "MCC", "PDP", "CP", "RIO", "CC", "EJB", "CJB", "MCC1",
    "MCC2", "MCC3", "PCC", "UPS", "XFP", "FCP",
}

catalog = json.loads((OUT / "tag_catalog.json").read_text())
selected = {row["tag"] for row in catalog["tags"][:6000]}
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
building_rel: dict[str, Counter[str]] = defaultdict(Counter)
parent_rel: dict[str, Counter[str]] = defaultdict(Counter)
pages_with_bld = 0
start = time.time()
try:
    for _doc, _page, text in con.execute(
        "SELECT doc_id, page_number, text_content FROM page_text"
    ):
        tags = set(TAG.findall(text or ""))
        if not tags:
            continue
        buildings = {tag for tag in tags if BUILDING.match(tag)}
        parents = {tag for tag in tags if tag.split("-")[1] in PARENT_TYPES}
        if buildings:
            pages_with_bld += 1
        for tag in tags & selected:
            if buildings and not BUILDING.match(tag):
                for building in buildings:
                    building_rel[tag][building] += 1
            for parent in parents:
                if parent != tag:
                    parent_rel[tag][parent] += 1
finally:
    con.close()
out = {
    "pages_with_buildings": pages_with_bld,
    "buildings": {
        tag: [[b, c] for b, c in counter.most_common(5)]
        for tag, counter in building_rel.items()
    },
    "parents": {
        tag: [[p, c] for p, c in counter.most_common(5)]
        for tag, counter in parent_rel.items()
    },
    "elapsed_seconds": round(time.time() - start, 2),
}
(OUT / "tag_relations.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
)
print(json.dumps({"buildings": len(building_rel), "parents": len(parent_rel), "pages": pages_with_bld, "elapsed": out["elapsed_seconds"]}, ensure_ascii=False))
