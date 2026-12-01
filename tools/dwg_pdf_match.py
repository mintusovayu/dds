"""CLI чистого matcher-а DWG → PDF (policy v1)."""

from __future__ import annotations

import argparse
import csv
import json
import time
from pathlib import Path

from dds_core.domain.dwg_pdf_matching import (
    DwgPdfMatch,
    MatchPolicy,
    match_dwg_to_pdf,
    summarize_matches,
    validate_matches,
)

FIELDS = [
    "dwg_path",
    "pdf_path",
    "method",
    "confidence",
    "candidates",
    "ambiguous",
    "variant",
    "reason",
]


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _row(match: DwgPdfMatch) -> dict[str, object]:
    return {
        "dwg_path": match.dwg_path,
        "pdf_path": match.pdf_path or "",
        "method": match.method.value,
        "confidence": match.confidence,
        "candidates": match.candidate_count,
        "ambiguous": int(match.ambiguous),
        "variant": match.variant,
        "reason": match.reason,
    }


def run(inventory: Path, output: Path, policy: MatchPolicy) -> dict[str, object]:
    with inventory.open(encoding="utf-8-sig") as stream:
        source = list(csv.DictReader(stream))
    dwg_paths = sorted(
        row["relative_path"] for row in source if row["relative_path"].lower().endswith(".dwg")
    )
    pdf_paths = sorted(
        row["relative_path"] for row in source if row["relative_path"].lower().endswith(".pdf")
    )
    started = time.perf_counter()
    matches = match_dwg_to_pdf(dwg_paths, pdf_paths, policy)
    elapsed = time.perf_counter() - started
    validate_matches(matches, dwg_paths, pdf_paths)
    rows = [_row(match) for match in matches]
    _write_csv(
        output / "dwg_pdf_associations.csv",
        [row for row in rows if row["pdf_path"]],
    )
    _write_csv(
        output / "dwg_pdf_unmatched.csv",
        [row for row in rows if not row["pdf_path"]],
    )
    summary = summarize_matches(matches)
    payload = {
        "policy": {
            "version": policy.version,
            "fuzzy_threshold": policy.fuzzy_threshold,
            "fuzzy_margin": policy.fuzzy_margin,
            "max_fuzzy_bucket": policy.max_fuzzy_bucket,
            "min_base_length": policy.min_base_length,
        },
        "dwg_total": summary.total,
        "matched": summary.matched,
        "unmatched": summary.unmatched,
        "ambiguous": summary.ambiguous,
        "methods": summary.methods,
        "pdfs_with_multiple_dwg": summary.pdfs_with_multiple_dwg,
        "elapsed_seconds": round(elapsed, 3),
    }
    (output / "summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", default="reports/rd-inventory/rd_files.csv")
    parser.add_argument("--output", default="reports/dwg-pdf-stage1")
    parser.add_argument("--fuzzy-threshold", type=float, default=0.90)
    parser.add_argument("--fuzzy-margin", type=float, default=0.02)
    parser.add_argument("--max-fuzzy-bucket", type=int, default=256)
    args = parser.parse_args()
    policy = MatchPolicy(
        fuzzy_threshold=args.fuzzy_threshold,
        fuzzy_margin=args.fuzzy_margin,
        max_fuzzy_bucket=args.max_fuzzy_bucket,
    )
    print(json.dumps(run(Path(args.inventory), Path(args.output), policy), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
