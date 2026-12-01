"""Анализ экспортированных имён файлов: паттерны и отклонения."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import statistics
from collections import Counter
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="dds_file_names.db")
    parser.add_argument("--output", default="reports/file_name_patterns.json")
    parser.add_argument(
        "--construction-csv",
        default="reports/construction_revisions.csv",
    )
    args = parser.parse_args()

    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    rows = [str(row[0]) for row in conn.execute("SELECT file_name FROM file_names")]
    hashes = [str(row[0]) for row in conn.execute("SELECT file_hash FROM file_names")]
    conn.close()
    hash_by_name = dict(zip(rows, hashes, strict=True))

    paths = [row.replace("\\", "/") for row in rows]
    names = [path.rsplit("/", 1)[-1] for path in paths]
    stems = [name.rsplit(".", 1)[0] for name in names]
    exts = Counter(name.rsplit(".", 1)[1] for name in names if "." in name)
    dirs = Counter(path.split("/")[0] if "/" in path else "(root)" for path in paths)
    depths = Counter(path.count("/") + 1 for path in paths)
    lengths = sorted(len(name) for name in names)

    core_re = re.compile(r"^1800-([A-Z0-9]{4})-(\d{3})-([A-Z]{2,6})-(\d{3})-(\d+)(.*)$")
    construction_re = re.compile(
        r"^(?P<base>1800-.+?)-(?P<kind>AS|FD|AD)"
        r"(?P<num>\d{3})(?:-(?P<tail>[A-Za-z0-9]+))?$"
    )
    construction: list[dict[str, str]] = []
    tqr_re = re.compile(r"(?:^|[-_])TQR(?:$|[-_])", re.IGNORECASE)
    tqr_names: list[str] = []
    a9pk_shapes: Counter[tuple[int, ...]] = Counter()
    a9pks_shapes: Counter[tuple[int, ...]] = Counter()
    other_shapes: Counter[tuple[int, ...]] = Counter()
    families: Counter[str] = Counter()
    variants: Counter[str] = Counter()
    types: Counter[str] = Counter()
    disciplines: Counter[str] = Counter()
    objects: Counter[str] = Counter()
    revisions: Counter[str] = Counter()
    suffixes: Counter[str] = Counter()
    examples: dict[str, list[str]] = {
        "compound_1800": [],
        "alpha_revision": [],
        "spaces": [],
        "lowercase": [],
        "other_malformed": [],
        "long_names": [],
    }

    for index, stem in enumerate(stems):
        if stem.startswith("1800-"):
            families["1800"] += 1
            match = core_re.match(stem)
            if match:
                obj, disc, doc_type, _seq, rev, tail = match.groups()
                types[doc_type] += 1
                disciplines[disc] += 1
                objects[obj] += 1
                revisions[rev] += 1
                if not tail:
                    variants["1800_core"] += 1
                elif re.fullmatch(r"_[A-Za-z0-9]+", tail):
                    variants["1800_suffix"] += 1
                    suffixes[tail] += 1
                elif tail.startswith("-"):
                    variants["1800_compound"] += 1
                    if len(examples["compound_1800"]) < 15:
                        examples["compound_1800"].append(stem)
                else:
                    variants["1800_variant"] += 1
            else:
                variants["1800_nonstandard"] += 1
                if len(examples["alpha_revision"]) < 15:
                    examples["alpha_revision"].append(stem)
        elif stem.startswith("A9PKS300-"):
            families["A9PKS300"] += 1
            a9pks_shapes[tuple(len(x) for x in stem.split("-"))] += 1
        elif stem.startswith("A9PK-"):
            families["A9PK"] += 1
            a9pk_shapes[tuple(len(x) for x in stem.split("-"))] += 1
        elif re.fullmatch(r"\d{4}-[A-Z]{3}-\d{5}-\d{2}(?:-\d+)?", stem):
            families["SGC"] += 1
            other_shapes[tuple(len(x) for x in stem.split("-"))] += 1
        else:
            families["other"] += 1
            other_shapes[tuple(len(x) for x in stem.split("-"))] += 1
            if len(examples["other_malformed"]) < 15:
                examples["other_malformed"].append(stem)

        if tqr_re.search(stem):
            tqr_names.append(stem)

        construction_match = construction_re.match(stem)
        if construction_match:
            item = construction_match.groupdict()
            construction.append(
                {
                    "file_name": names[index],
                    "base": item["base"] or "",
                    "kind": item["kind"] or "",
                    "number": item["num"] or "",
                    "tail": item["tail"] or "",
                    "file_hash": hash_by_name.get(rows[index], ""),
                }
            )

        if " " in stem and len(examples["spaces"]) < 15:
            examples["spaces"].append(stem)
        if stem != stem.upper() and len(examples["lowercase"]) < 15:
            examples["lowercase"].append(stem)
        suffix_match = re.search(r"_([A-Za-z0-9]+)$", stem)
        if suffix_match:
            suffixes[suffix_match.group(1)] += 1

    for name in sorted(names, key=len, reverse=True)[:15]:
        examples["long_names"].append(name)

    construction_bases = {item["base"] for item in construction}
    construction_missing = sorted(base for base in construction_bases if base not in set(stems))
    construction_by_code: Counter[tuple[str, str]] = Counter(
        (item["kind"], item["number"]) for item in construction
    )
    construction_tails: Counter[str] = Counter(item["tail"] for item in construction)
    construction_base_revisions: Counter[str] = Counter(
        item["base"].split("-")[-1] for item in construction
    )
    construction_by_base: Counter[str] = Counter(item["base"] for item in construction)
    construction_multi = {base: count for base, count in construction_by_base.items() if count > 1}
    construction_both = sorted(
        base
        for base in construction_bases
        if {item["kind"] for item in construction if item["base"] == base} == {"AS", "FD"}
    )
    construction_summary = {
        "total": len(construction),
        "by_code": {
            f"{kind}{number}": count for (kind, number), count in construction_by_code.most_common()
        },
        "by_kind": dict(Counter(item["kind"] for item in construction)),
        "tails": dict(construction_tails.most_common()),
        "base_revisions": dict(construction_base_revisions.most_common()),
        "unique_bases": len(construction_bases),
        "bases_with_multiple_sheets": construction_multi,
        "bases_with_both_as_and_fd": construction_both,
        "bases_missing_official_document": construction_missing,
        "examples": construction[:20],
    }

    result = {
        "total": len(names),
        "unique_names": len(set(names)),
        "unique_stems": len(set(stems)),
        "hash_duplicates": len(hashes) - len(set(hashes)),
        "extensions": dict(exts),
        "top_directories": dict(dirs.most_common(10)),
        "path_depths": {str(k): v for k, v in depths.items()},
        "length": {
            "min": lengths[0],
            "p50": statistics.median(lengths),
            "p95": lengths[int(len(lengths) * 0.95)],
            "max": lengths[-1],
        },
        "spaces": sum(" " in stem for stem in stems),
        "lowercase_stems": sum(stem != stem.upper() for stem in stems),
        "families": dict(families.most_common()),
        "variants": dict(variants.most_common()),
        "top_types": dict(types.most_common(20)),
        "top_disciplines": dict(disciplines.most_common(15)),
        "top_objects": dict(objects.most_common(20)),
        "top_revisions": dict(revisions.most_common(20)),
        "top_suffixes": dict(suffixes.most_common(20)),
        "a9pk_shapes": [
            {"shape": list(shape), "count": count} for shape, count in a9pk_shapes.most_common(15)
        ],
        "a9pks300_shapes": [
            {"shape": list(shape), "count": count} for shape, count in a9pks_shapes.most_common(10)
        ],
        "other_shapes": [
            {"shape": list(shape), "count": count} for shape, count in other_shapes.most_common(10)
        ],
        "examples": examples,
        "construction_revisions": construction_summary,
        "tqr_in_names_export": {
            "total": len(tqr_names),
            "examples": tqr_names[:20],
        },
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    csv_path = Path(args.construction_csv)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    if construction:
        import csv

        with csv_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(
                csv_file,
                fieldnames=[
                    "file_name",
                    "base",
                    "kind",
                    "number",
                    "tail",
                    "file_hash",
                ],
            )
            writer.writeheader()
            writer.writerows(construction)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
