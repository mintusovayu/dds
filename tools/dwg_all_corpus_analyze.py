"""Analyze a completed all-DWG JSONL run (counts, versions, failures, outliers)."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from collections import Counter
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = [
        json.loads(line)
        for line in Path(args.results).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ok = [row for row in rows if row.get("ok")]
    failed = [row for row in rows if not row.get("ok")]
    sizes = sorted(row.get("size", 0) for row in rows)
    totals = {
        "files": len(rows),
        "ok": len(ok),
        "failed": len(failed),
        "parse_success": round(len(ok) / max(1, len(rows)), 6),
        "bytes": sum(row.get("size", 0) for row in rows),
        "source_unchanged": all(row.get("source_unchanged") for row in ok) if ok else True,
        "entities": sum(row.get("entities", 0) for row in ok),
        "text": sum(row.get("text", 0) for row in ok),
        "mtext": sum(row.get("mtext", 0) for row in ok),
        "attributes": sum(row.get("attributes", 0) for row in ok),
        "dimensions": sum(row.get("dimensions", 0) for row in ok),
        "tables": sum(row.get("tables", 0) for row in ok),
        "inserts": sum(row.get("inserts", 0) for row in ok),
        "unknown": sum(row.get("unknown", 0) for row in ok),
        "nonempty_text": sum(row.get("nonempty_text", 0) for row in ok),
        "docs_with_text": sum(1 for row in ok if row.get("nonempty_text", 0) > 0),
        "docs_without_text": sum(1 for row in ok if row.get("nonempty_text", 0) == 0),
        "versions": Counter(row.get("version", "") for row in ok).most_common(),
        "size_p50": sizes[len(sizes) // 2] if sizes else 0,
        "size_p95": sizes[max(0, int(len(sizes) * 0.95) - 1)] if sizes else 0,
        "size_max": sizes[-1] if sizes else 0,
        "total_ms_p50": round(statistics.median([row.get("total_ms", 0) for row in ok]), 1) if ok else 0,
        "total_ms_p95": sorted(row.get("total_ms", 0) for row in ok)[max(0, int(len(ok) * 0.95) - 1)] if ok else 0,
        "transfer_ms_p50": round(statistics.median([row.get("transfer_ms", 0) for row in ok]), 1) if ok else 0,
        "transfer_ms_p95": sorted(row.get("transfer_ms", 0) for row in ok)[max(0, int(len(ok) * 0.95) - 1)] if ok else 0,
        "duplicate_hashes": sum(1 for count in Counter(row.get("sha256") for row in ok).values() if count > 1),
        "top_errors": Counter(row.get("error", "")[:300] for row in failed).most_common(30),
    }
    with (out / "analysis.json").open("w", encoding="utf-8") as stream:
        json.dump(totals, stream, ensure_ascii=False, indent=2)
    with (out / "top_slow.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["path", "size", "entities", "total_ms", "transfer_ms"])
        writer.writeheader()
        for row in sorted(ok, key=lambda r: r.get("total_ms", 0), reverse=True)[:100]:
            writer.writerow({key: row.get(key, "") for key in writer.fieldnames})
    with (out / "failures.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["path", "size", "error", "total_ms"])
        writer.writeheader()
        for row in failed:
            writer.writerow({key: row.get(key, "") for key in writer.fieldnames})
    lines = [
        "# All-DWG corpus analysis",
        "",
        "```json",
        json.dumps(totals, ensure_ascii=False, indent=2),
        "```",
        "",
        "Top slow files: `top_slow.csv`; failures: `failures.csv`.",
    ]
    (out / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(totals, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
