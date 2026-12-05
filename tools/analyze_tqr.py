"""Анализ TQR-документов (technical query) в рабочей БД."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

TQR_RE = re.compile(r"(?:^|[-_])TQR(?:$|[-_])", re.IGNORECASE)
STRICT_RE = re.compile(
    r"^(?P<base>1800-[A-Z0-9]{4}-\d{3})-TQR-"
    r"(?P<sequence>\d{3})-(?P<revision>[A-Za-z0-9]+)$"
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="dds_database.db")
    parser.add_argument("--csv", default="reports/tqr_documents.csv")
    parser.add_argument("--json", default="reports/tqr_documents.json")
    args = parser.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows = list(
        conn.execute(
            "SELECT file_path, file_hash FROM documents WHERE file_path LIKE '%TQR%' COLLATE NOCASE"
        )
    )
    conn.close()

    records: list[dict[str, str]] = []
    malformed: list[str] = []
    prefixes: Counter[str] = Counter()
    objects: Counter[str] = Counter()
    disciplines: Counter[str] = Counter()
    sequences: Counter[str] = Counter()
    revisions: Counter[str] = Counter()
    shapes: Counter[tuple[int, ...]] = Counter()

    for path, file_hash in rows:
        normalized = str(path).replace("\\", "/")
        prefix = normalized.split("/")[0] if "/" in normalized else ""
        name = normalized.rsplit("/", 1)[-1]
        stem = name.rsplit(".", 1)[0] if "." in name else name
        if not TQR_RE.search(stem):
            continue
        prefixes[prefix] += 1
        shapes[tuple(len(part) for part in stem.split("-"))] += 1
        match = STRICT_RE.match(stem)
        if match is None:
            malformed.append(stem)
            continue
        parts = match.group("base").split("-")
        object_code, discipline = parts[1], parts[2]
        objects[object_code] += 1
        disciplines[discipline] += 1
        sequences[match.group("sequence")] += 1
        revisions[match.group("revision")] += 1
        records.append(
            {
                "file_name": name,
                "prefix": prefix,
                "base": match.group("base"),
                "type": "TQR",
                "sequence": match.group("sequence"),
                "revision": match.group("revision"),
                "file_hash": str(file_hash),
            }
        )

    summary = {
        "total": len(records),
        "malformed_total": len(malformed),
        "malformed_examples": malformed[:20],
        "unique_names": len({r["file_name"] for r in records}),
        "unique_hashes": len({r["file_hash"] for r in records}),
        "prefixes": dict(prefixes.most_common(10)),
        "shapes": [
            {"shape": list(shape), "count": count} for shape, count in shapes.most_common(10)
        ],
        "top_objects": dict(objects.most_common(20)),
        "top_disciplines": dict(disciplines.most_common(10)),
        "top_sequences": dict(sequences.most_common(15)),
        "revisions": dict(revisions.most_common(20)),
        "examples": records[:20],
    }

    csv_path = Path(args.csv)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=[
                "file_name",
                "prefix",
                "base",
                "type",
                "sequence",
                "revision",
                "file_hash",
            ],
        )
        writer.writeheader()
        writer.writerows(records)

    json_path = Path(args.json)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
