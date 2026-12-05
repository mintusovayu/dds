"""Ассоциация DWG → PDF по реестру РД.

Правило: каждая DWG получает не более одной PDF. Сначала точное
совпадение нормализованного имени, затем ограниченный similarity-fallback
(как в native_file_matcher), иначе DWG помечается unmatched.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path, PurePosixPath

from dds_core.application.native_file_matcher import match_native_files

_PREFIX_LENGTHS = (8, 16, 24, 32, 48)
_VARIANT_RE = re.compile(
    r"(?:[\s_-]+)(?P<kind>native|original|source|editable|edit|translation|translated)"
    r"(?:[\s_-]*(?P<version>v?\d+|rev\d+))?"
    r"(?:[\s_-]+(?P<lang>en|eng|rus|ru|env))?$",
    re.IGNORECASE,
)


def _profile(path: str) -> tuple[str, str, str, str]:
    """Возвращает base-имя и вариант (translation/native, язык, версия)."""
    name = str(path).replace("\\", "/").rsplit("/", 1)[-1]
    stem = name.rsplit(".", 1)[0] if "." in name else name
    stem = stem.casefold()
    kind = lang = version = ""
    match = _VARIANT_RE.search(stem)
    if match:
        kind = (match.group("kind") or "").lower()
        lang = (match.group("lang") or "").lower()
        version = (match.group("version") or "").lower()
        stem = stem[: match.start()]
    base = "".join(ch for ch in stem if ch.isalnum())
    return base, kind, lang, version


def _parent(path: str) -> str:
    return str(PurePosixPath(path.replace("\\", "/")).parent)


def _top(path: str) -> str:
    parts = path.replace("\\", "/").split("/")
    return parts[0] if len(parts) > 1 else "(root)"


def _is_pdf(path: str) -> bool:
    return path.replace("\\", "/").lower().endswith(".pdf")


def _is_dwg(path: str) -> bool:
    return path.replace("\\", "/").lower().endswith(".dwg")


def _choose_exact(candidates: list[str], dwg: str) -> tuple[str, str, float]:
    """Выбирает PDF среди точных кандидатов по близости пути."""
    parent = _parent(dwg)
    top = _top(dwg)
    def key(path: str) -> tuple[int, int, int, str]:
        same_parent = int(_parent(path) == parent)
        same_top = int(_top(path) == top)
        # Более короткий путь стабильнее как резервный критерий.
        return (-same_parent, -same_top, len(path), path.casefold())
    chosen = sorted(candidates, key=key)[0]
    if _parent(chosen) == parent:
        kind = "exact_same_parent"
    elif _top(chosen) == top:
        kind = "exact_same_top"
    else:
        kind = "exact_ambiguous"
    return chosen, kind, 1.0


def associate(dwg_paths: list[str], pdf_paths: list[str]) -> list[dict[str, object]]:
    """Строит по одной PDF-ассоциации на каждый DWG.

    Сначала используется расширенная нормализация вариантов имени
    (``_NATIVE``, ``_NATIVE_EN``, ``_TRANSLATION2``, ``_NATIVE_v1``).
    Вариант PDF выбирается по семье (translation/native/original),
    языку, каталогу и top-level. Без кандидата DWG остаётся unmatched.
    """
    by_base: dict[str, list[tuple[str, str, str, str, str, str]]] = defaultdict(list)
    by_prefix: dict[int, dict[str, list[tuple[str, str, str, str, str, str]]]] = {
        n: defaultdict(list) for n in _PREFIX_LENGTHS
    }
    for path in pdf_paths:
        base, kind, lang, version = _profile(path)
        if len(base) < 8:
            continue
        item = (path, base, kind, lang, version, _parent(path))
        by_base[base].append(item)
        for n in _PREFIX_LENGTHS:
            by_prefix[n][base[:n]].append(item)

    result: list[dict[str, object]] = []
    for dwg in dwg_paths:
        base, dwg_kind, dwg_lang, _dwg_version = _profile(dwg)
        if len(base) < 8:
            result.append({"dwg_path": dwg, "pdf_path": "", "method": "unmatched", "confidence": 0.0, "candidates": 0, "variant": dwg_kind or "none", "reason": "normalized name shorter than 8"})
            continue
        candidates = by_base.get(base, [])
        if not candidates:
            result.append({"dwg_path": dwg, "pdf_path": "", "method": "unmatched", "confidence": 0.0, "candidates": 0, "variant": dwg_kind or "none", "reason": "no PDF with same base stem"})
            continue
        parent = _parent(dwg)
        top = _top(dwg)

        def score(
            item: tuple[str, str, str, str, str, str],
            _dwg_kind: str = dwg_kind,
            _dwg_lang: str = dwg_lang,
            _dwg_parent: str = parent,
            _dwg_top: str = top,
        ) -> tuple[float, str]:
            path, _base, pdf_kind, pdf_lang, _pdf_version, pdf_parent = item
            value = 0.0
            # Совпадение варианта важнее простого совпадения каталога.
            if _dwg_kind == "translation":
                value += 5.0 if pdf_kind == "translation" else 0.0
            elif _dwg_kind in {"native", "original", "source", "editable", "edit"}:
                if _dwg_lang in {"en", "eng", "env"}:
                    value += 5.0 if pdf_kind == "translation" else 0.0
                elif pdf_kind in {"native", "original", "source", "editable", "edit"}:
                    value += 3.0
                elif pdf_kind == "":
                    value += 4.0
            else:
                value += 5.0 if pdf_kind == "" else 0.0
            if pdf_lang and pdf_lang == _dwg_lang:
                value += 2.0
            if pdf_parent == _dwg_parent:
                value += 2.0
            if _top(path) == _dwg_top:
                value += 1.0
            # При равенстве — стабильный короткий путь.
            return value, path.casefold()

        ranked = sorted(candidates, key=score, reverse=True)
        best_score, best = score(ranked[0])
        second_score = score(ranked[1])[0] if len(ranked) > 1 else -1.0
        best_item = ranked[0]
        chosen = best_item[0]
        ambiguous = len(ranked) > 1 and best_score == second_score
        if dwg_kind:
            method = "variant_exact"
        else:
            method = "exact_same_parent" if _parent(chosen) == parent else ("exact_same_top" if _top(chosen) == top else "exact_ambiguous")
        if ambiguous:
            method += "_ambiguous"
        result.append({"dwg_path": dwg, "pdf_path": chosen, "method": method, "confidence": 1.0 if not ambiguous else 0.99, "candidates": len(ranked), "variant": dwg_kind or "none", "reason": "extended normalized stem"})

    # Не оставляем DWG без попытки similarity: это нужно для имён,
    # где variant-суффикс не распознан. Ограничения те же, что в DDS.
    for row in result:
        if row["pdf_path"]:
            continue
        dwg = str(row["dwg_path"])
        base, _kind, _lang, _version = _profile(dwg)
        sim_candidates: list[tuple[str, str, str, str, str, str]] = []
        for n in _PREFIX_LENGTHS:
            bucket = by_prefix[n].get(base[:n], [])
            if bucket and len(bucket) <= 256:
                sim_candidates = bucket
                break
        if not sim_candidates:
            continue
        parent = _parent(dwg)
        scored: list[tuple[float, str]] = []
        for path, cand_base, _ck, _cl, _cv, cand_parent in sim_candidates:
            ratio = SequenceMatcher(None, base, cand_base).ratio()
            if cand_parent == parent:
                ratio += 0.02
            scored.append((ratio, path))
        scored.sort(key=lambda item: (-item[0], item[1]))
        if not scored:
            continue
        best_score, best = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0.0
        if best_score >= 0.90 and best_score - second >= 0.02:
            row["pdf_path"] = best
            row["method"] = "similar"
            row["confidence"] = round(min(0.99, best_score), 3)
            row["reason"] = "similarity fallback"
    return result

def _write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def run(inventory: Path, output: Path) -> dict[str, object]:
    with inventory.open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    dwg = sorted(r["relative_path"] for r in rows if _is_dwg(r["relative_path"]))
    pdf = sorted(r["relative_path"] for r in rows if _is_pdf(r["relative_path"]))
    associations = associate(dwg, pdf)
    by_method = Counter(str(r["method"]) for r in associations)
    pdf_used = Counter(str(r["pdf_path"]) for r in associations if r["pdf_path"])
    multiple_dwg = {path: count for path, count in pdf_used.items() if count > 1}
    matched = [r for r in associations if r["pdf_path"]]
    unmatched = [r for r in associations if not r["pdf_path"]]

    # Сравнение с текущим DDS-матчером (направление PDF → native).
    dds = match_native_files({p: p for p in pdf}, dwg)
    dds_map = {m.file_path: m.doc_id for m in dds}
    dds_unmatched = [p for p in dwg if p not in dds_map]
    same = sum(1 for r in matched if dds_map.get(str(r["dwg_path"])) == r["pdf_path"])
    different = [r for r in matched if dds_map.get(str(r["dwg_path"])) != r["pdf_path"]]
    only_proposed = [r for r in matched if str(r["dwg_path"]) not in dds_map]
    only_dds = [p for p in dds_map if not any(r["dwg_path"] == p for r in matched)]

    output.mkdir(parents=True, exist_ok=True)
    fields = ["dwg_path", "pdf_path", "method", "confidence", "candidates", "variant", "reason"]
    _write_csv(output / "dwg_pdf_associations.csv", associations, fields)
    _write_csv(output / "dwg_pdf_unmatched.csv", unmatched, fields)
    _write_csv(output / "dds_vs_proposed_diffs.csv", different, fields)

    dds_rows = [
        {
            "dwg_path": m.file_path,
            "pdf_path": m.doc_id,
            "method": m.match_kind,
            "confidence": m.confidence,
        }
        for m in dds
    ]
    _write_csv(output / "dds_native_associations.csv", dds_rows, ["dwg_path", "pdf_path", "method", "confidence"])
    _write_csv(
        output / "dds_unmatched.csv",
        [{"dwg_path": p} for p in dds_unmatched],
        ["dwg_path"],
    )
    comparison = []
    for row in associations:
        dwg_path = str(row["dwg_path"])
        proposed = str(row["pdf_path"] or "")
        dds_pdf = dds_map.get(dwg_path, "")
        comparison.append(
            {
                "dwg_path": dwg_path,
                "proposed_pdf": proposed,
                "dds_pdf": dds_pdf,
                "same": int(bool(proposed) and proposed == dds_pdf),
            }
        )
    _write_csv(
        output / "dds_comparison.csv",
        comparison,
        ["dwg_path", "proposed_pdf", "dds_pdf", "same"],
    )
    (output / "dds_vs_proposed.json").write_text(
        json.dumps(
            {
                "dwg_total": len(dwg),
                "pdf_total": len(pdf),
                "proposed_matched": len(matched),
                "proposed_unmatched": len(unmatched),
                "methods": dict(by_method),
                "pdfs_with_multiple_dwg": len(multiple_dwg),
                "dds_matched": len(dds),
                "dds_unmatched": len(dds_unmatched),
                "same_as_dds": same,
                "different_from_dds": len(different),
                "only_proposed": len(only_proposed),
                "only_dds": len(only_dds),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    summary = {
        "dwg_total": len(dwg),
        "pdf_total": len(pdf),
        "matched": len(matched),
        "unmatched": len(unmatched),
        "methods": dict(by_method),
        "pdfs_with_multiple_dwg": len(multiple_dwg),
        "dds": {"matched": len(dds), "unmatched": len(dds_unmatched), "same_as_dds": same, "different": len(different)},
    }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", default="reports/rd-inventory/rd_files.csv")
    parser.add_argument("--output", default="reports/dwg-pdf")
    args = parser.parse_args()
    print(json.dumps(run(Path(args.inventory), Path(args.output)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
