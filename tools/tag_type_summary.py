"""Summarizes instrument type codes from extracted Instrument Index rows."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

rows: list[dict[str, Any]] = json.loads(Path("reports/tag_research/ind_tags.json").read_text(encoding="utf-8"))
counts: Counter[str] = Counter()
descriptions: dict[str, Counter[str]] = defaultdict(Counter)
for row in rows:
    code = row["tag"].split("-")[1]
    counts[code] += 1
    descriptions[code][str(row["instrument_type"])] += 1
result: dict[str, Any] = {
    "tags": len(rows),
    "types": [
        {
            "code": code,
            "tags": count,
            "examples": [
                {"description": value, "tags": n}
                for value, n in descriptions[code].most_common(3)
            ],
        }
        for code, count in counts.most_common()
    ],
}
Path("reports/tag_research/tag_types.json").write_text(
    json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
)
for item in result["types"][:30]:
    print(item["code"], item["tags"], item["examples"][0]["description"])
