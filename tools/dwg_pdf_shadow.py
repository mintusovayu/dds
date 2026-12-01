"""Stage 2: теневое сравнение pure matcher v1 с текущим DDS."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path, PureWindowsPath
from typing import Any

from dds_core.application.native_file_matcher import match_native_files
from dds_core.domain.dwg_pdf_matching import MatchPolicy

FIELDS = [
    "dwg_path", "v1_pdf_path", "dds_pdf_path", "category",
    "method", "confidence", "variant", "candidates", "ambiguous",
    "recommended_decision", "review_priority", "note",
]


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def _write_csv(path: Path, rows: Iterable[Mapping[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _top(path: str) -> str:
    parts = path.replace("\\", "/").split("/")
    return parts[0] if len(parts) > 1 else "(root)"


def _basename(path: str) -> str:
    return PureWindowsPath(path).name


def _diff_note(row: dict[str, str], dds_pdf: str) -> str:
    if _top(row["pdf_path"]) == _top(row["dwg_path"]):
        return "v1 предпочёл PDF из того же top-level, что и DWG"
    if _top(dds_pdf) == _top(row["dwg_path"]):
        return "DDS предпочёл PDF из того же top-level"
    return "top-level различается; требуется решение"


def build(inventory: Path, stage1: Path, output: Path) -> dict[str, object]:
    inventory_rows = _read_csv(inventory)
    dwg = sorted(r["relative_path"] for r in inventory_rows if r["relative_path"].lower().endswith(".dwg"))
    pdf = sorted(r["relative_path"] for r in inventory_rows if r["relative_path"].lower().endswith(".pdf"))
    v1_rows = _read_csv(stage1 / "dwg_pdf_associations.csv")
    unmatched_rows = _read_csv(stage1 / "dwg_pdf_unmatched.csv")
    v1 = {r["dwg_path"]: r for r in v1_rows}
    unmatched = {r["dwg_path"]: r for r in unmatched_rows}

    # DDS baseline — тот же pure wrapper, что и production matcher.
    dds_matches = match_native_files({p: p for p in pdf}, dwg)
    dds = {m.file_path: m for m in dds_matches}

    diff: list[dict[str, Any]] = []
    same: list[dict[str, Any]] = []
    new: list[dict[str, Any]] = []
    only_dds: list[str] = []
    for dwg_path in dwg:
        if dwg_path in v1 and dwg_path in dds:
            row = v1[dwg_path]
            if row["pdf_path"] == dds[dwg_path].doc_id:
                same.append({"dwg_path": dwg_path, "pdf_path": row["pdf_path"]})
            else:
                diff.append(
                    {
                        "dwg_path": dwg_path,
                        "v1_pdf_path": row["pdf_path"],
                        "dds_pdf_path": dds[dwg_path].doc_id,
                        "method": row["method"],
                        "confidence": row["confidence"],
                        "variant": row["variant"],
                        "candidates": row["candidates"],
                        "ambiguous": row["ambiguous"],
                        "category": "dds_diff",
                        "recommended_decision": "v1",
                        "review_priority": "high",
                        "note": _diff_note(row, dds[dwg_path].doc_id),
                    }
                )
        elif dwg_path in v1:
            row = v1[dwg_path]
            category = "new_similar" if row["method"] == "similar" else "new_exact"
            new.append(
                {
                    "dwg_path": dwg_path,
                    "v1_pdf_path": row["pdf_path"],
                    "dds_pdf_path": "",
                    "method": row["method"],
                    "confidence": row["confidence"],
                    "variant": row["variant"],
                    "candidates": row["candidates"],
                    "ambiguous": row["ambiguous"],
                    "category": category,
                    "recommended_decision": "v1",
                    "review_priority": "high" if category == "new_similar" else "normal",
                    "note": "DDS не нашёл пару; v1 нашёл variant/exact" if category == "new_exact" else "similarity fallback",
                }
            )
        elif dwg_path in dds:
            only_dds.append(dwg_path)
    # unmatched rows — тоже объект review.
    for dwg_path, row in unmatched.items():
        new.append(
            {
                "dwg_path": dwg_path,
                "v1_pdf_path": "",
                "dds_pdf_path": "",
                "method": row["method"],
                "confidence": row["confidence"],
                "variant": row["variant"],
                "candidates": row["candidates"],
                "ambiguous": row["ambiguous"],
                "category": "unmatched",
                "recommended_decision": "no_pdf",
                "review_priority": "high",
                "note": row["reason"],
            }
        )

    # Golden: все рискованные случаи + детерминированная выборка обычных.
    golden: list[dict[str, Any]] = list(diff)
    golden.extend([r for r in new if r["category"] == "new_similar"])
    golden.extend([r for r in new if r["category"] == "unmatched"])
    golden.extend([r for r in new if r["ambiguous"] == "1"])
    # Обычные new_exact — равномерная детерминированная выборка до 30.
    normal_new = sorted(
        (r for r in new if r["category"] == "new_exact"),
        key=lambda r: hashlib.sha256(str(r["dwg_path"]).encode()).hexdigest(),
    )
    golden.extend(normal_new[:30])
    # 29 уже совпавших DDS.
    normal_same = sorted(same, key=lambda r: hashlib.sha256(str(r["dwg_path"]).encode()).hexdigest())
    for row in normal_same[:32]:
        golden.append(
            {
                "dwg_path": row["dwg_path"],
                "v1_pdf_path": row["pdf_path"],
                "dds_pdf_path": row["pdf_path"],
                "method": "exact",
                "confidence": "1.0",
                "variant": "base",
                "candidates": "1",
                "ambiguous": "0",
                "category": "dds_same",
                "recommended_decision": "dds",
                "review_priority": "low",
                "note": "совпадает с DDS",
            }
        )
    # Убрать дубли DWG, сохранив порядок приоритетов.
    seen: set[str] = set()
    golden_unique: list[dict[str, Any]] = []
    for row in golden:
        key = str(row["dwg_path"])
        if key not in seen:
            seen.add(key)
            golden_unique.append(row)
    golden = golden_unique[:300]

    output.mkdir(parents=True, exist_ok=True)
    _write_csv(output / "diffs.csv", diff, FIELDS)
    _write_csv(output / "new_matches.csv", new, FIELDS)
    _write_csv(output / "golden_review.csv", golden, FIELDS)
    _write_csv(output / "same_dds.csv", same, ["dwg_path", "pdf_path"])
    _write_csv(output / "only_dds.csv", [{"dwg_path": p} for p in only_dds], ["dwg_path"])

    methods = Counter(str(r["method"]) for r in new)
    variants = Counter(str(r["variant"]) for r in new)
    new_exact = [r for r in new if r["category"] == "new_exact"]
    summary = {
        "policy": MatchPolicy().version,
        "dwg_total": len(dwg),
        "pdf_total": len(pdf),
        "v1_matched": len(v1),
        "v1_unmatched": len(unmatched),
        "dds_matched": len(dds),
        "same_dds": len(same),
        "diff_dds": len(diff),
        "only_dds": len(only_dds),
        "new_matches": len(new_exact),
        "new_similar": len([r for r in new if r["category"] == "new_similar"]),
        "unmatched": len([r for r in new if r["category"] == "unmatched"]),
        "new_methods": dict(methods),
        "new_variants": dict(variants),
        "golden_size": len(golden),
        "golden_categories": dict(Counter(str(r["category"]) for r in golden)),
    }
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "golden_manifest.json").write_text(
        json.dumps(
            {
                "golden_size": len(golden),
                "sha256": hashlib.sha256((output / "golden_review.csv").read_bytes()).hexdigest(),
                "categories": dict(Counter(str(r["category"]) for r in golden)),
                "policy": MatchPolicy().version,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", default="reports/rd-inventory/rd_files.csv")
    parser.add_argument("--stage1", default="reports/dwg-pdf-stage1")
    parser.add_argument("--output", default="reports/dwg-pdf-stage2")
    args = parser.parse_args()
    print(
        json.dumps(
            build(Path(args.inventory), Path(args.stage1), Path(args.output)),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
