"""Offline-бенчмарк качества поиска DDS.

Назначение
----------
Сравнить старый и новый режимы поиска на независимом наборе запросов
с известной релевантностью, не меняя рабочую БД.

Набор строится из `page_text`:

- идентификаторы (теги/коды) без фиксированного формата;
- мутации: confusable-символы, разделители, опечатки;
- естественно-языковые фразы.

Для каждого запроса известен исходный документ/страница. Оцениваются
Recall@k, MRR@k и bootstrap-доверительные интервалы; это позволяет
сравнивать режимы на одних и тех же парах запросов.

Пример:

    .venv/bin/python tools/search_quality_eval.py \
        --db dds_reliability.db --cases 120 --limit 10

Режимы:

- ``baseline`` — текущий SearchEngine;
- ``confusable`` — экспериментальное расширение запроса
  confusable-вариантами (не production).
"""

from __future__ import annotations

import argparse
import hashlib
import random
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.identifier_extraction import is_identifier_query
from dds_core.application.search_engine import SearchEngine
from dds_core.domain.models import SearchFilters
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_repository import (
    SqliteDocumentRepository,
)
from dds_core.infrastructure.sqlite_identifier_repository import (
    SqliteIdentifierRepository,
)

_IDENTIFIER_RE = re.compile(r"[^\s]{5,48}")
_DIGIT_RE = re.compile(r"\d")
_LETTER_RE = re.compile(r"[A-Za-zА-Яа-яЁё]")

# Группы визуально/цифро-буквенно неоднозначных символов.
_CONFUSABLE_GROUPS: tuple[str, ...] = (
    "aа",
    "bв",
    "eе",
    "kк",
    "mм",
    "hн",
    "oо0",
    "pр",
    "cс",
    "tт",
    "yу",
    "xх",
    "zз3",
    "4ч",
    "6бb",
    "1il",
    "5s",
    "8b",
)
_CONFUSABLE: dict[str, tuple[str, ...]] = {}
for group in _CONFUSABLE_GROUPS:
    variants = tuple(dict.fromkeys(list(group) + list(group.upper())))
    for ch in group + group.upper():
        _CONFUSABLE[ch] = variants


@dataclass(frozen=True)
class QueryCase:
    """Один запрос с известной исходной страницей."""

    query_id: str
    query: str
    kind: str
    doc_id: str
    page_number: int
    source: str


def _strip_punctuation(value: str) -> str:
    return value.strip(".,;:!?()[]{}\"'«»")


def _deterministic_rows(conn, sample_size: int) -> list[tuple]:
    """Детерминированная выборка страниц (без ORDER BY RANDOM)."""
    total = int(conn.execute("SELECT count(*) FROM page_text").fetchone()[0])
    if total == 0:
        return []
    step = max(1, total // max(1, sample_size))
    return conn.execute(
        "SELECT doc_id, page_number, text_content FROM page_text "
        "WHERE rowid % ? = 0 ORDER BY rowid LIMIT ?",
        (step, sample_size),
    ).fetchall()


def _make_queries(db_path: str, cases: int, seed: int = 42) -> list[QueryCase]:
    """Строит детерминированный набор запросов из page_text."""
    import sqlite3

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = _deterministic_rows(conn, max(cases * 80, 1000))
    finally:
        conn.close()

    rng = random.Random(seed)
    selected: list[QueryCase] = []
    seen: set[str] = set()
    for doc_id, page_number, text in rows:
        if len(selected) >= cases:
            break
        for match in _IDENTIFIER_RE.finditer(text):
            candidate = _strip_punctuation(match.group(0))
            if not (5 <= len(candidate) <= 48):
                continue
            if not (_DIGIT_RE.search(candidate) and _LETTER_RE.search(candidate)):
                continue
            if candidate in seen:
                continue
            seen.add(candidate)
            base = candidate
            variants = _mutations(base, rng)
            for kind, query in variants:
                selected.append(
                    QueryCase(
                        query_id=f"{doc_id}:{page_number}:{len(selected)}",
                        query=query,
                        kind=kind,
                        doc_id=doc_id,
                        page_number=page_number,
                        source=base,
                    )
                )
            break
    return selected


def _mutations(value: str, rng: random.Random) -> list[tuple[str, str]]:
    """Возвращает оригинал и несколько независимых мутаций тега."""
    result: list[tuple[str, str]] = [("tag_original", value)]
    chars = list(value)
    positions = [i for i, ch in enumerate(chars) if ch in _CONFUSABLE]
    if positions:
        pos = rng.choice(positions)
        alternatives = [v for v in _CONFUSABLE[chars[pos]] if v != chars[pos]]
        if alternatives:
            chars[pos] = rng.choice(alternatives)
            result.append(("tag_confusable", "".join(chars)))
    if "-" in value or "_" in value:
        separator = "_" if "-" in value else "-"
        mutated = value.replace("-", "\0").replace("_", "\0").replace("\0", separator)
        if mutated != value:
            result.append(("tag_separator", mutated))
    if len(value) >= 8:
        pos = rng.randrange(1, len(value) - 1)
        typo = value[:pos] + value[pos + 1 :]
        result.append(("tag_typo", typo))
    return result


def _words_query(text: str, rng: random.Random) -> str | None:
    """Строит естественно-языковой запрос из фразы страницы."""
    words = [w for w in re.findall(r"[А-Яа-яЁёA-Za-z]{4,}", text) if len(w) >= 4]
    if len(words) < 3:
        return None
    start = rng.randrange(0, max(1, len(words) - 3))
    return " ".join(words[start : start + 3])


def _make_natural(db_path: str, count: int, seed: int = 7) -> list[QueryCase]:
    import sqlite3

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = _deterministic_rows(conn, count * 20)
    finally:
        conn.close()
    rng = random.Random(seed)
    result: list[QueryCase] = []
    for doc_id, page_number, text in rows:
        query = _words_query(text, rng)
        if query is None:
            continue
        result.append(
            QueryCase(
                query_id=f"natural:{doc_id}:{page_number}",
                query=query,
                kind="natural",
                doc_id=doc_id,
                page_number=page_number,
                source=query,
            )
        )
        if len(result) >= count:
            break
    return result


def _confusable_variants(query: str, limit: int = 32) -> list[str]:
    """Генерирует ограниченный набор confusable-вариантов запроса."""
    variants = [query]
    positions = [i for i, ch in enumerate(query) if ch in _CONFUSABLE]
    for i in positions:
        current = list(variants)
        for value in current:
            chars = list(value)
            for alternative in _CONFUSABLE.get(chars[i], ()):
                if alternative == chars[i]:
                    continue
                mutated = "".join([*chars[:i], alternative, *chars[i + 1 :]])
                if mutated not in variants:
                    variants.append(mutated)
                    if len(variants) >= limit:
                        return variants
    return variants


def _confusable_or_query(variants: list[str]) -> str:
    """Собирает один OR-запрос из вариантов (без N SQL-проходов)."""
    quoted = []
    for variant in variants:
        escaped = variant.replace('"', '""')
        quoted.append(f'"{escaped}"')
    return " OR ".join(quoted)


def _merge_results(results: list[list]) -> list:
    """Объединяет результаты нескольких запросов по doc_id."""
    by_doc: dict[str, Any] = {}
    for batch in results:
        for result in batch:
            existing = by_doc.get(result.doc_id)
            if existing is None:
                by_doc[result.doc_id] = result
            elif result.relevance_score < existing.relevance_score:
                # BM25 rank отрицательный: меньше — релевантнее.
                by_doc[result.doc_id] = result
    return sorted(by_doc.values(), key=lambda r: (r.relevance_score, r.doc_id))


@dataclass(frozen=True)
class _SimpleHit:
    """Минимальный результат identifier-поиска для метрик."""

    doc_id: str
    page_number: int


def _evaluate_mode(
    engine: SearchEngine,
    identifier_repo: SqliteIdentifierRepository,
    cases: list[QueryCase],
    mode: str,
    k: int,
) -> dict:
    """Выполняет один режим и возвращает метрики."""
    hits: list[int] = []
    page_hits: list[int] = []
    rr: list[float] = []
    latencies: list[float] = []
    empty = 0
    errors = 0
    for case in cases:
        started = time.monotonic()
        results: list[Any] = []
        try:
            if mode == "identifier" and case.kind != "natural" and is_identifier_query(case.query):
                identifier_hits = identifier_repo.search(case.query, limit=k)
                results = [
                    _SimpleHit(hit.doc_id, hit.page_number) for hit in identifier_hits
                ]
            elif mode == "confusable" and case.kind != "natural":
                variants = _confusable_variants(case.query)
                results, _ = engine.search_with_count(
                    query=_confusable_or_query(variants),
                    filters=SearchFilters(),
                    limit=k,
                    offset=0,
                )
            else:
                results, _ = engine.search_with_count(
                    query=case.query, filters=SearchFilters(), limit=k, offset=0
                )
        except Exception:
            # Некорректный FTS-синтаксис (например, скобки в теге) —
            # это провал поиска, а не падение бенчмарка.
            results = []
            errors += 1
        latencies.append((time.monotonic() - started) * 1000)
        if not results:
            empty += 1
        rank = next(
            (i for i, r in enumerate(results, 1) if r.doc_id == case.doc_id),
            None,
        )
        hits.append(1 if rank is not None and rank <= k else 0)
        rr.append(1.0 / rank if rank is not None else 0.0)
        page_hit = False
        for r in results[:k]:
            if r.doc_id != case.doc_id:
                continue
            if isinstance(r, _SimpleHit):
                page_hit = r.page_number == case.page_number
            else:
                page_hit = any(p.page_number == case.page_number for p in r.pages)
            if page_hit:
                break
        page_hits.append(1 if page_hit else 0)
    return {
        "mode": mode,
        "cases": len(cases),
        "recall_at_k": sum(hits) / len(cases) if cases else 0.0,
        "page_recall_at_k": sum(page_hits) / len(cases) if cases else 0.0,
        "mrr": sum(rr) / len(cases) if cases else 0.0,
        "zero_result_rate": empty / len(cases) if cases else 0.0,
        "error_rate": errors / len(cases) if cases else 0.0,
        "latency_p50_ms": sorted(latencies)[len(latencies) // 2] if latencies else 0.0,
        "latency_p95_ms": (
            sorted(latencies)[min(len(latencies) - 1, int(len(latencies) * 0.95))]
            if latencies
            else 0.0
        ),
    }


def _bootstrap_delta(
    baseline: list[int],
    candidate: list[int],
    iterations: int = 5000,
    seed: int = 1,
) -> tuple[float, float, float]:
    """Парный bootstrap для среднего delta(candidate - baseline)."""
    rng = random.Random(seed)
    deltas = [c - b for b, c in zip(baseline, candidate, strict=True)]
    observed = sum(deltas) / len(deltas) if deltas else 0.0
    samples: list[float] = []
    for _ in range(iterations):
        sample = [deltas[rng.randrange(len(deltas))] for _ in deltas]
        samples.append(sum(sample) / len(sample))
    samples.sort()
    return (
        observed,
        samples[int(iterations * 0.025)],
        samples[int(iterations * 0.975)],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline-бенчмарк качества поиска")
    parser.add_argument("--db", required=True)
    parser.add_argument("--cases", type=int, default=120)
    parser.add_argument("--natural", type=int, default=30)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--mode", choices=("baseline", "confusable", "identifier", "all"), default="both")
    args = parser.parse_args()

    cases = _make_queries(args.db, args.cases)
    cases.extend(_make_natural(args.db, args.natural))

    db = SQLiteAdapter(args.db, read_connections=2)
    document_repository = SqliteDocumentRepository(db)
    baseline_engine = SearchEngine(
        FTS5SearchBackend(db), document_repository
    )
    identifier_repo = SqliteIdentifierRepository(db)
    try:
        modes = (
            ("baseline",)
            if args.mode == "baseline"
            else ("confusable",)
            if args.mode == "confusable"
            else ("identifier",)
            if args.mode == "identifier"
            else ("baseline", "confusable", "identifier")
        )
        metrics = {
            mode: _evaluate_mode(
                baseline_engine, identifier_repo, cases, mode, args.limit
            )
            for mode in modes
        }
        if len(modes) >= 2:
            by_kind: dict[str, dict[str, list[int]]] = {}
            for case in cases:
                base = _evaluate_mode(
                    baseline_engine,
                    identifier_repo,
                    [case],
                    "baseline",
                    args.limit,
                )
                empty_buckets: dict[str, list[int]] = {"baseline": []}
                for mode in modes[1:]:
                    empty_buckets[mode] = []
                bucket = by_kind.setdefault(case.kind, empty_buckets)
                bucket["baseline"].append(
                    1 if base["recall_at_k"] > 0 else 0
                )
                for mode in modes[1:]:
                    candidate = _evaluate_mode(
                        baseline_engine,
                        identifier_repo,
                        [case],
                        mode,
                        args.limit,
                    )
                    bucket[mode].append(
                        1 if candidate["recall_at_k"] > 0 else 0
                    )
            for kind, buckets in sorted(by_kind.items()):
                for mode in modes[1:]:
                    delta, low, high = _bootstrap_delta(
                        buckets["baseline"], buckets[mode]
                    )
                    metrics[f"delta:{mode}:{kind}"] = {
                        "delta_recall": delta,
                        "ci95_low": low,
                        "ci95_high": high,
                    }
        query_hash = hashlib.sha256(
            "\n".join(f"{case.kind}:{case.query}" for case in cases).encode("utf-8")
        ).hexdigest()
        print(__import__("json").dumps(
            {
                "cases": len(cases),
                "query_set_sha256": query_hash,
                "metrics": metrics,
            },
            ensure_ascii=False,
            indent=2,
        ))
    finally:
        db.close()


if __name__ == "__main__":
    main()
