"""Классификация имён: official/AS/FD/TQR/unclassified."""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.file_name_parser import parse_document_name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="dds_file_names.db")
    parser.add_argument("--csv", default="reports/name_categories.csv")
    parser.add_argument("--json", default="reports/name_categories.json")
    args = parser.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows = list(conn.execute("SELECT file_name, file_hash FROM file_names"))
    conn.close()

    records: list[dict[str, str]] = []
    counts: Counter[str] = Counter(
        {
            "working_documentation": 0,
            "as": 0,
            "fd": 0,
            "tqr": 0,
            "unclassified": 0,
        }
    )
    for path, file_hash in rows:
        parsed = parse_document_name(str(path))
        category = (
            parsed.role
            if parsed.is_valid and parsed.role in {"official", "as", "fd", "tqr"}
            else "unclassified"
        )
        if category == "official":
            category = "working_documentation"
        counts[category] += 1
        records.append(
            {
                "file_name": str(path),
                "file_hash": str(file_hash),
                "category": category,
                "family_key": parsed.family_key or "",
                "official_revision": parsed.official_revision or "",
                "reason": "" if category != "unclassified" else "name_not_matched",
            }
        )

    csv_path = Path(args.csv)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=[
                "file_name",
                "file_hash",
                "category",
                "family_key",
                "official_revision",
                "reason",
            ],
        )
        writer.writeheader()
        writer.writerows(records)

    unclassified = [record for record in records if record["category"] == "unclassified"]
    summary = {
        "total": len(records),
        "counts": dict(counts),
        "unclassified": unclassified,
    }
    Path(args.json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
