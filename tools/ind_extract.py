"""Read-only extraction of Instrument Index rows (research prototype)."""

from __future__ import annotations

import csv
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

TAG = re.compile(r"^(\d{4}-[A-Z]{2,6}\s*-\s*\d{3,4}[A-Z]?)$")
TYPE = re.compile(r"^([A-Z]{2,4})\s*-\s*(.+)$")
PID = re.compile(r"^\d{4}-\d{3}-PID-\d+$")
LYD = re.compile(r"(?<![\w-])((?:A9PKS\d+-)?\d{4}-\d{3,4}-LYD-[\w-]+)")
DST = re.compile(r"(?<![\w-])(\d{4}-\d{4}-\d{3}-DST-[\w-]+|\d{4}-\d{3}-\d{3}-DST-[\w-]+)")
IO = re.compile(r"^(?:HART_)?(?:AI|AO|DI|DO|AIH|AOH|DIH|DOH|RTD|TC)(?:\s+\S+)?$")
LINE = re.compile(r"\b\d{4}-W[A-Z0-9]{2,4}-[\w-]+")
TAG_ANY = re.compile(r"(?<![\w-])(\d{4}-[A-Z]{2,6}-\d{3,4}(?:-[A-Z0-9]{1,4})?)(?![\w-])")
PANEL_TYPES = {"PCC", "RIO", "CJB", "EJB", "IJB", "CP", "MCC", "PDP", "PLC", "UPS", "ERM", "SWG", "XFP", "FCP"}
EQUIP_TYPES = {"TNK", "PUM", "FAN", "HTR", "AHU", "CVB", "PKG", "WTP", "STP", "BIN", "CYC", "MLB", "MLS", "LUS", "THK", "CRA", "CRH", "PHT", "EQP", "HST", "HTU", "SYC", "HFL", "NER", "RCP", "XFI", "BCH", "SWG", "MCC", "PDP", "FCP", "XFP", "UPS"}
NOT_SERVICE = re.compile(r"^(?:---|\d+|[A-Z0-9-]+)$")


def _clean(value: str) -> str:
    return " ".join(value.split())


def main() -> None:
    con = sqlite3.connect("file:stage4_db_copy.db?mode=ro", uri=True)
    rows = list(
        con.execute(
            "SELECT p.doc_id,p.page_number,p.text_content,d.doc_title,d.file_path "
            "FROM page_text p JOIN documents d ON d.doc_id=p.doc_id "
            "WHERE d.document_type_code='IND'"
        )
    )
    con.close()
    extracted: dict[str, dict[str, object]] = {}
    field_coverage: Counter[str] = Counter()
    duplicates = 0
    for doc, page, text, title, path in rows:
        lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
        starts: list[tuple[int, str]] = []
        for i, line in enumerate(lines):
            if not TAG.match(line):
                continue
            if i + 1 >= len(lines):
                continue
            nxt = lines[i + 1]
            if NOT_SERVICE.match(nxt) or TAG.match(nxt):
                continue
            j = i + 1
            has_type = False
            while j < len(lines) and j < i + 12:
                if TAG.match(lines[j]) and j > i + 1:
                    break
                if TYPE.match(lines[j]):
                    has_type = True
                    break
                j += 1
            if has_type:
                starts.append((i, re.sub(r"\s+", "", line)))
        for idx, (start, tag) in enumerate(starts):
            end = starts[idx + 1][0] if idx + 1 < len(starts) else len(lines)
            segment = lines[start:end]
            type_idx = next(
                (k for k, line in enumerate(segment) if TYPE.match(line) and k > 0),
                None,
            )
            if type_idx is None:
                continue
            tm = TYPE.match(segment[type_idx])
            assert tm is not None
            service_lines = [
                line for line in segment[1:type_idx]
                if line not in {"---"} and not re.fullmatch(r"\d+", line)
            ]
            type_lines = [re.sub(r"\s+\d{4}-\d{3}-PID-\d+$", "", tm.group(2).strip())]
            k = type_idx + 1
            while k < len(segment) and len(type_lines) < 3:
                if PID.match(segment[k]) or segment[k] == "---":
                    break
                if TYPE.match(segment[k]) or TAG.match(segment[k]):
                    break
                type_lines.append(segment[k])
                k += 1
            joined = "\n".join(segment)
            pids = [value for value in joined.splitlines() if PID.match(value)]
            lyd = [match.group(1) for line in segment for match in [LYD.search(line)] if match]
            dst = [match.group(1) for line in segment for match in [DST.search(line)] if match]
            ios = [value for value in joined.splitlines() if IO.match(value)]
            all_tags = TAG_ANY.findall(joined)
            panels = [
                value for value in all_tags
                if value.split("-")[1] in PANEL_TYPES and value != tag
            ]
            equip = [
                value for value in all_tags
                if value.split("-")[1] in EQUIP_TYPES and value != tag
            ]
            lines_found = LINE.findall(joined)
            plant = next(
                (line for line in reversed(segment) if re.match(r"^\d{4}\s*-\s*.+", line)),
                "",
            )
            record = {
                "tag": tag,
                "doc_id": doc,
                "page": page,
                "doc_title": title,
                "file_path": path,
                "service": _clean(" ".join(service_lines)),
                "instrument_type": _clean(" ".join(type_lines)),
                "pid": pids[0] if pids else "",
                "location_drawing": lyd[0] if lyd else "",
                "datasheet": dst[0] if dst else "",
                "io": ios[0] if ios else "",
                "panel": panels[0] if panels else "",
                "equipment": equip[0] if equip else "",
                "line": lines_found[0] if lines_found else "",
                "plant_group": plant,
            }
            for key in ("service", "instrument_type", "pid", "location_drawing", "datasheet", "io", "panel", "equipment", "line", "plant_group"):
                if record[key]:
                    field_coverage[key] += 1
            if tag in extracted:
                duplicates += 1
            extracted[tag] = record
    out = Path("reports/tag_research/ind_tags.json")
    out.write_text(json.dumps(list(extracted.values()), ensure_ascii=False, indent=2), encoding="utf-8")
    with Path("reports/tag_research/ind_tags.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(next(iter(extracted.values())).keys()))
        writer.writeheader()
        writer.writerows(extracted.values())
    print(
        json.dumps(
            {
                "tags": len(extracted),
                "duplicates": duplicates,
                "coverage": dict(field_coverage),
            },
            ensure_ascii=False,
        )
    )
    for record in list(extracted.values())[:5]:
        print(record)


if __name__ == "__main__":
    main()
