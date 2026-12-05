"""Probe: extract tag/service/instrument-type rows from Instrument Index pages."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

TAG = re.compile(r"^(\d{4}-[A-Z]{2,6}\s*-\s*\d{3,4}[A-Z]?)$")
TYPE = re.compile(r"^([A-Z]{2,4})\s*-\s*(.+)$")
PID = re.compile(r"^\d{4}-\d{3}-PID-\d+$")
FIELD = re.compile(r"^(?:---|\d{4}-\d{2,4}-(?:LYD|DST|PID|DTL)-[\w-]+)$")
con = sqlite3.connect("file:stage4_db_copy.db?mode=ro", uri=True)
rows = con.execute(
    "SELECT p.doc_id,p.page_number,p.text_content FROM page_text p "
    "JOIN documents d ON d.doc_id=p.doc_id WHERE d.document_type_code='IND'"
)
parsed: dict[str, dict[str, str]] = {}
type_counts: Counter[str] = Counter()
type_desc: dict[str, Counter[str]] = defaultdict(Counter)
for doc, page, text in rows:
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    for i, line in enumerate(lines):
        m = TAG.match(line)
        if not m:
            continue
        if i == 0 or len(lines[i - 1]) > 4:
            continue
        tag = re.sub(r"\s+", "", line)
        service: list[str] = []
        j = i + 1
        while j < len(lines) and not TYPE.match(lines[j]) and len(service) < 6:
            if lines[j] not in {"---", "Page"}:
                service.append(lines[j])
            j += 1
        if j >= len(lines) or not TYPE.match(lines[j]):
            continue
        tm = TYPE.match(lines[j])
        if tm is None:
            continue
        code = tm.group(1)
        type_parts = [tm.group(2).strip()]
        j += 1
        while j < len(lines) and not PID.match(lines[j]) and lines[j] != "---":
            if TYPE.match(lines[j]):
                break
            if len(type_parts) < 3:
                type_parts.append(lines[j])
            j += 1
        if not service:
            continue
        typ = " ".join(type_parts)
        parsed[tag] = {
            "doc_id": doc,
            "page": str(page),
            "service": " ".join(service),
            "type_code": code,
            "instrument_type": typ,
        }
        type_counts[code] += 1
        type_desc[code][typ] += 1
con.close()
out = {
    "tags": len(parsed),
    "type_codes": type_counts.most_common(50),
    "type_examples": {
        code: [value for value, _ in counter.most_common(3)]
        for code, counter in type_desc.items()
    },
    "samples": dict(list(parsed.items())[:50]),
}
Path("reports/tag_research/ind_probe.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"tags": len(parsed), "type_codes": type_counts.most_common(25)}, ensure_ascii=False))
