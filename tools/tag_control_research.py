"""Контрольная выборка тегов из резервной БД: поиск и подсветка.

Читает БД в режиме ``mode=ro``. Выборка стратифицирована по
``page_text.rowid``: из каждой из N страт выбирается одинаковое число
страниц; с каждой страницы берётся один уникальный тег.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import statistics
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.highlights_service import HighlightsService
from dds_core.infrastructure.fts5.match_builder import normalize_search_query
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor

_TOKEN_RE = re.compile(r"[^\s]{5,48}")
_DIGIT_RE = re.compile(r"\d")
_LETTER_RE = re.compile(r"[A-Za-zА-Яа-яЁё]")
_PUNCT = ".,;:!?()[]{}\"'«»"


def _connect(path: str) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _extract_tags(text: str, limit: int = 5) -> list[str]:
    """Извлекает до ``limit`` различных тегов со страницы."""
    result: list[str] = []
    seen: set[str] = set()
    for match in _TOKEN_RE.finditer(text):
        token = match.group(0).strip(_PUNCT)
        if not 5 <= len(token) <= 48 or token in {"-", "_"}:
            continue
        if not _DIGIT_RE.search(token) or not _LETTER_RE.search(token):
            continue
        if any(unicodedata.category(ch) in {"Cc", "Cf"} for ch in token):
            continue
        if token in seen:
            continue
        seen.add(token)
        result.append(token)
        if len(result) >= limit:
            break
    return result


def _extract_tag(text: str) -> str | None:
    tags = _extract_tags(text, 1)
    return tags[0] if tags else None


def _page_rows(conn: sqlite3.Connection) -> list[tuple[int, str, int]]:
    return conn.execute(
        "SELECT rowid, doc_id, page_number FROM page_text ORDER BY rowid"
    ).fetchall()


def _collect_stratified_tags(
    conn: sqlite3.Connection,
    rows: list[tuple[int, str, int]],
    *,
    strata: int,
    per_stratum: int,
    target_per_stratum: int,
) -> tuple[list[dict[str, Any]], Counter[int], int]:
    """Собирает уникальные теги равномерно по стратам."""
    selected: list[dict[str, Any]] = []
    by_stratum: Counter[int] = Counter()
    seen: set[str] = set()
    pages_considered = 0
    size = math.ceil(len(rows) / strata)
    for stratum in range(strata):
        chunk = rows[stratum * size : (stratum + 1) * size]
        if not chunk:
            continue
        # Равномерно распределяем кандидатов по страте.
        count = min(per_stratum, len(chunk))
        step = max(1, len(chunk) // count)
        candidates = [chunk[min(len(chunk) - 1, i * step)] for i in range(count)]
        for start in range(0, len(candidates), 100):
            if by_stratum[stratum] >= target_per_stratum:
                break
            batch = candidates[start : start + 100]
            ids = [item[0] for item in batch]
            placeholders = ",".join("?" for _ in ids)
            texts = {
                int(rowid): str(text)
                for rowid, text in conn.execute(
                    f"SELECT rowid, text_content FROM page_text WHERE rowid IN ({placeholders})",
                    ids,
                )
            }
            for rowid, doc_id, page_number in batch:
                pages_considered += 1
                if by_stratum[stratum] >= target_per_stratum:
                    break
                for tag in _extract_tags(texts.get(rowid, ""), 5):
                    if by_stratum[stratum] >= target_per_stratum:
                        break
                    if tag in seen:
                        continue
                    seen.add(tag)
                    by_stratum[stratum] += 1
                    selected.append(
                        {
                            "tag": tag,
                            "doc_id": doc_id,
                            "page_number": page_number,
                            "rowid": rowid,
                            "stratum": stratum,
                        }
                    )
    return selected, by_stratum, pages_considered


def _clean_tag(value: str) -> str | None:
    tag = value.strip(_PUNCT)
    if not 5 <= len(tag) <= 48 or tag in {"-", "_"}:
        return None
    if not _LETTER_RE.search(tag):
        return None
    if any(unicodedata.category(ch) in {"Cc", "Cf"} for ch in tag):
        return None
    return tag


def _collect_identifier_tags(
    conn: sqlite3.Connection,
    *,
    tags: int,
    strata: int,
    per_stratum: int,
) -> tuple[list[dict[str, Any]], Counter[int], int]:
    """Выбирает теги из document_identifiers, стратифицированно по identifier_id."""
    lo, hi = conn.execute(
        "SELECT MIN(identifier_id), MAX(identifier_id) FROM document_identifiers"
    ).fetchone()
    lo, hi = int(lo or 1), int(hi or 1)
    width = max(1, math.ceil((hi - lo + 1) / strata))
    target = max(1, tags // strata)
    selected: list[dict[str, Any]] = []
    by_stratum: Counter[int] = Counter()
    seen: set[str] = set()
    rows_considered = 0
    for stratum in range(strata):
        start = lo + stratum * width
        end = min(hi, start + width - 1)
        if start > end:
            continue
        candidates = [
            start + max(0, ((end - start) * i) // max(1, per_stratum - 1))
            for i in range(per_stratum)
        ]
        candidates = sorted(set(candidates))
        for offset in range(0, len(candidates), 200):
            if by_stratum[stratum] >= target:
                break
            chunk = candidates[offset : offset + 200]
            placeholders = ",".join("?" for _ in chunk)
            rows = conn.execute(
                "SELECT identifier_id, doc_id, page_number, original "
                f"FROM document_identifiers WHERE identifier_id IN ({placeholders}) "
                "ORDER BY identifier_id",
                chunk,
            ).fetchall()
            rows_considered += len(rows)
            for _iid, doc_id, page_number, original in rows:
                if by_stratum[stratum] >= target:
                    break
                tag = _clean_tag(str(original))
                if not tag or tag in seen:
                    continue
                seen.add(tag)
                by_stratum[stratum] += 1
                selected.append(
                    {
                        "tag": tag,
                        "doc_id": str(doc_id),
                        "page_number": int(page_number),
                        "stratum": stratum,
                    }
                )
    return selected, by_stratum, rows_considered


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, int(len(ordered) * p)))]


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "p50": None, "p95": None, "max": None, "mean": None}
    return {
        "n": len(values),
        "p50": round(statistics.median(values), 2),
        "p95": round(_percentile(values, 0.95) or 0, 2),
        "max": round(max(values), 2),
        "mean": round(statistics.fmean(values), 2),
    }


def _search_one(
    conn: sqlite3.Connection, tag: str
) -> tuple[list[tuple[str, int, float]], str | None]:
    try:
        match = normalize_search_query(tag)
        rows = conn.execute(
            "SELECT doc_id, page_number, bm25(text_index_fts) "
            "FROM text_index_fts WHERE text_index_fts MATCH ? "
            "ORDER BY 3 LIMIT 10",
            (match,),
        ).fetchall()
        return [(str(r[0]), int(r[1]), float(r[2])) for r in rows], None
    except Exception as exc:
        return [], f"{type(exc).__name__}: {exc}"


def _highlight_one(
    extractor: PyMuPDFTextExtractor,
    highlights: HighlightsService,
    root: Path,
    rel_path: str,
    page_number: int,
    tag: str,
) -> dict[str, Any]:
    path = (root / rel_path).resolve()
    if not path.is_file():
        return {"status": "missing_file"}
    try:
        document = extractor.open_document(str(path))
        try:
            index = document.build_word_index(page_number)
        finally:
            document.close()
        boxes, applied, confidence = highlights.search_highlights(index, [tag])
        bad = sum(
            1
            for box in boxes
            if not (0 <= box.x <= 1 and 0 <= box.y <= 1 and 0 <= box.w <= 1 and 0 <= box.h <= 1)
        )
        return {
            "status": "ok",
            "boxes": len(boxes),
            "bad_boxes": bad,
            "applied_transform": bool(applied),
            "confidence": confidence,
        }
    except Exception as exc:
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--rd", required=True)
    parser.add_argument("--source", choices=("identifiers", "pages"), default="identifiers")
    parser.add_argument("--tags", type=int, default=10000)
    parser.add_argument("--strata", type=int, default=100)
    parser.add_argument("--per-stratum", type=int, default=300)
    parser.add_argument("--highlight-limit", type=int, default=0, help="0 = все найденные")
    parser.add_argument("--output", default="reports/tag_control_research.json")
    parser.add_argument("--seed", type=int, default=20261121)
    args = parser.parse_args()

    conn = _connect(args.db)
    try:
        if args.source == "identifiers":
            selected, by_stratum, pages_considered = _collect_identifier_tags(
                conn,
                tags=args.tags,
                strata=args.strata,
                per_stratum=max(args.per_stratum, 500),
            )
        else:
            rows = _page_rows(conn)
            target_per_stratum = max(1, args.tags // args.strata)
            selected, by_stratum, pages_considered = _collect_stratified_tags(
                conn,
                rows,
                strata=args.strata,
                per_stratum=args.per_stratum,
                target_per_stratum=target_per_stratum,
            )
        seen = {item["tag"] for item in selected}

        # Документы для подсветки.
        doc_ids = sorted({item["doc_id"] for item in selected})
        docs: dict[str, str] = {}
        for start in range(0, len(doc_ids), 500):
            chunk = doc_ids[start : start + 500]
            placeholders = ",".join("?" for _ in chunk)
            for doc_id, file_path in conn.execute(
                f"SELECT doc_id, file_path FROM documents WHERE doc_id IN ({placeholders})",
                chunk,
            ):
                docs[str(doc_id)] = str(file_path)

        search_latencies: list[float] = []
        rank_list: list[int] = []
        found = 0
        source_doc = 0
        source_page = 0
        search_errors = 0
        zero = 0
        severity: Counter[str] = Counter()
        found_items: list[dict[str, Any]] = []
        for item in selected:
            started = time.monotonic()
            results, error = _search_one(conn, item["tag"])
            search_latencies.append((time.monotonic() - started) * 1000)
            if error:
                search_errors += 1
                severity["search_error"] += 1
                continue
            if not results:
                zero += 1
                severity["zero_result"] += 1
                continue
            found += 1
            rank = next(
                (
                    i
                    for i, (doc_id, _page, _score) in enumerate(results, 1)
                    if doc_id == item["doc_id"]
                ),
                None,
            )
            if rank is not None:
                source_doc += 1
                rank_list.append(rank)
                if any(
                    doc_id == item["doc_id"] and page == item["page_number"]
                    for doc_id, page, _score in results
                ):
                    source_page += 1
                else:
                    severity["source_page_missing"] += 1
            else:
                severity["source_doc_missing_top10"] += 1
            found_items.append({**item, "rank": rank, "result_count": len(results)})

        # Подсветка: все найденные или заданный лимит.
        if args.highlight_limit and args.highlight_limit < len(found_items):
            # Детерминированный равномерный срез.
            step = len(found_items) / args.highlight_limit
            found_items = [found_items[int(i * step)] for i in range(args.highlight_limit)]
        extractor = PyMuPDFTextExtractor()
        highlights = HighlightsService()
        root = Path(args.rd).resolve()
        hl_ok = hl_missing = hl_error = hl_zero = hl_bad = 0
        hl_boxes: list[int] = []
        hl_failures: list[dict[str, str]] = []
        for item in found_items:
            rel = docs.get(item["doc_id"])
            if rel is None:
                hl_missing += 1
                continue
            result = _highlight_one(
                extractor,
                highlights,
                root,
                rel,
                int(item["page_number"]),
                item["tag"],
            )
            if result["status"] == "missing_file":
                hl_missing += 1
                continue
            if result["status"] == "error":
                hl_error += 1
                if len(hl_failures) < 20:
                    hl_failures.append({"tag": item["tag"], **result})
                continue
            hl_ok += 1
            hl_boxes.append(int(result["boxes"]))
            if result["boxes"] == 0:
                hl_zero += 1
                if len(hl_failures) < 20:
                    hl_failures.append({"tag": item["tag"], "status": "zero_boxes"})
            hl_bad += int(result["bad_boxes"])

        report = {
            "database": str(Path(args.db).resolve()),
            "source": args.source,
            "rd_directory": str(root),
            "sample": {
                "requested_tags": args.tags,
                "selected_tags": len(selected),
                "unique_tags": len(seen),
                "strata": args.strata,
                "pages_considered": pages_considered,
                "documents_covered": len({item["doc_id"] for item in selected}),
                "stratum_min": min(by_stratum.values()) if by_stratum else 0,
                "stratum_max": max(by_stratum.values()) if by_stratum else 0,
                "stratum_nonempty": len(by_stratum),
                "tag_length": _stats([len(item["tag"]) for item in selected]),
                "tag_kinds": dict(Counter(_kind(item["tag"]) for item in selected)),
            },
            "search": {
                "tags": len(selected),
                "found": found,
                "zero_results": zero,
                "search_errors": search_errors,
                "source_doc_top10": source_doc,
                "source_page_top10": source_page,
                "recall_doc_top10": round(source_doc / len(selected), 4) if selected else 0,
                "recall_page_top10": round(source_page / len(selected), 4) if selected else 0,
                "zero_result_rate": round(zero / len(selected), 4) if selected else 0,
                "error_rate": round(search_errors / len(selected), 4) if selected else 0,
                "rank": _stats([float(r) for r in rank_list]),
                "latency_ms": _stats(search_latencies),
                "severity": dict(severity),
            },
            "highlight": {
                "attempted_found": len(found_items),
                "ok": hl_ok,
                "missing_file": hl_missing,
                "error": hl_error,
                "zero_boxes": hl_zero,
                "bad_boxes": hl_bad,
                "boxes": _stats([float(x) for x in hl_boxes]),
                "failures": hl_failures,
            },
            "tags": selected,
        }
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            json.dumps(
                {k: v for k, v in report.items() if k != "tags"}, ensure_ascii=False, indent=2
            )
        )
    finally:
        conn.close()


def _kind(tag: str) -> str:
    if "/" in tag:
        return "slash"
    if "-" in tag:
        return "hyphen"
    if "." in tag:
        return "dot"
    if "_" in tag:
        return "underscore"
    return "plain"


if __name__ == "__main__":
    main()
