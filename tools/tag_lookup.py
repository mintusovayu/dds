"""Prototype tag resolver built from the read-only research indexes."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path("reports/tag_research")


def _load(name: str) -> Any:
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def _suffix_parent(tag: str) -> str:
    for suffix in ("-PAC", "-PDC", "-M", "-A", "-B", "-C", "-1", "-2", "-3", "-4", "-5"):
        if tag.endswith(suffix) and len(tag) > len(suffix) + 5:
            return tag[: -len(suffix)]
    return ""


def lookup(tag: str) -> dict[str, object]:
    tag = tag.strip().upper().replace(" ", "")
    ind = {row["tag"]: row for row in _load("ind_tags.json")}
    catalog = {row["tag"]: row for row in _load("tag_catalog.json")["tags"]}
    titles = {row["tag"]: row for row in _load("tag_titles.json")["top"]}
    relations = _load("tag_relations.json")
    identity = ind.get(tag, {})
    meta = catalog.get(tag, {})
    return {
        "tag": tag,
        "wbs": tag[:4],
        "type": tag.split("-")[1] if "-" in tag else "",
        "parent": _suffix_parent(tag),
        "identity": identity,
        "title_evidence": titles.get(tag, {}).get("samples", []),
        "building_candidates": relations.get("buildings", {}).get(tag, []),
        "parent_candidates": relations.get("parents", {}).get(tag, []),
        "snippets": meta.get("snippets", [])[:3],
        "pages": meta.get("pages", 0),
        "documents": meta.get("documents", 0),
        "confidence": (
            "A: Instrument Index row"
            if identity
            else "B: title or description evidence"
            if titles.get(tag) or meta
            else "C: WBS/type only"
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    args = parser.parse_args()
    print(json.dumps(lookup(args.tag), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
