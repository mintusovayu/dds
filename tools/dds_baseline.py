"""Stage 0 baseline for the read-only DDS database copy.

The tool never opens the database for writing: it uses ``mode=ro`` with
``immutable=1`` so SQLite cannot create WAL/SHM files or checkpoint a
live copy.  It records database metadata, representative query timings,
query plans and a golden set of search results used later to compare a
migration with the current behavior.
"""

from __future__ import annotations

import argparse
import json
import signal
import sqlite3
import statistics
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any, cast

from dds_core.domain.interfaces import IDatabase
from dds_core.domain.models import SearchFilters
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend
from dds_core.infrastructure.sqlite_document_card_repository import (
    SqliteDocumentCardRepository,
)

DOMAIN_TERMS = [
    "гидро",
    "корпус",
    "насос",
    "фундамент",
    "арматура",
    "труба",
    "изоляция",
    "бетон",
    "вентиляция",
    "канализация",
    "электрика",
    "кабель",
    "резервуар",
    "дробилка",
    "мельница",
    "конвейер",
    "конструкция",
    "проект",
    "схема",
    "узел",
    "деталь",
    "монтаж",
    "испытание",
    "заземление",
    "пожар",
    "вода",
    "давление",
    "расход",
    "температура",
    "материал",
]
STOP_WORDS = {
    "который",
    "которая",
    "которые",
    "этого",
    "этому",
    "также",
    "после",
    "перед",
    "между",
    "через",
    "может",
    "должен",
    "должна",
    "должно",
    "быть",
    "были",
    "есть",
    "нет",
    "для",
    "при",
    "или",
    "если",
    "только",
    "тогда",
    "более",
    "менее",
    "около",
    "лист",
    "листа",
    "листов",
    "страница",
    "страницы",
    "рисунок",
}
PHRASES = [
    "корпус крупного дробления",
    "гидроизоляция фундамента",
    "насосная станция",
    "трубопровод высокого давления",
    "монтаж металлоконструкций",
    "система вентиляции",
    "кабельная продукция",
    "пожарная безопасность",
    "испытание оборудования",
    "строительные конструкции",
    "электрические сети",
    "автоматизация процессов",
    "гидротехническое сооружение",
    "оборудование дробильного корпуса",
    "проектная документация",
    "рабочая документация",
    "антикоррозийное покрытие",
    "теплоизоляция трубопровода",
    "система водоснабжения",
    "система водоотведения",
]
LAYOUT_QUERIES = [
    "ЕС-423-1",
    "EC-423-1",
    "ТРУБА",
    "TUBE",
    "НАСОС",
    "HACOC",
    "1800-1410-214-DTL-001",
    "A9PKS300-0000-100-LST-003",
]


class ReadOnlyDB:
    """Minimal IDatabase adapter over an immutable read-only connection."""

    def __init__(self, path: str, *, immutable: bool = True) -> None:
        # immutable=1 обязателен для копии: он не создаёт -wal/-shm
        # и не может изменить источник. Минус — SQLite игнорирует
        # WAL копии; wal_bytes фиксируется отдельно в meta.
        mode = "immutable=1" if immutable else ""
        suffix = f"&{mode}" if mode else ""
        self.conn = sqlite3.connect(
            f"file:{path}?mode=ro{suffix}",
            uri=True,
            timeout=30,
            check_same_thread=False,
        )
        self.conn.execute("PRAGMA query_only=ON")

    def execute(self, query: str, params: tuple = ()) -> list:
        return self.conn.execute(query, params).fetchall()

    def close(self) -> None:
        self.conn.close()


def _timed(fn: Callable[[], Any], timeout: float = 30.0) -> tuple[float, Any]:
    """Run a callable with a Unix alarm; return (seconds, result)."""

    def _alarm(_signum: int, _frame: object) -> None:
        raise TimeoutError("query timed out")

    # SIGALRM нельзя ставить из worker-потоков baseline.  В пуле
    # полагаемся на SQLite timeout/общий таймаут benchmark, а не на
    # signal.
    use_alarm = threading.current_thread() is threading.main_thread()
    previous = signal.signal(signal.SIGALRM, _alarm) if use_alarm else None
    if use_alarm:
        signal.alarm(max(1, int(timeout)))
    try:
        started = time.perf_counter()
        result = fn()
        return time.perf_counter() - started, result
    finally:
        if use_alarm:
            signal.alarm(0)
            assert previous is not None
            signal.signal(signal.SIGALRM, previous)


def _stats(values: list[float]) -> dict[str, float | int]:
    ordered = sorted(values)
    if not ordered:
        return {"n": 0, "p50_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
    return {
        "n": len(ordered),
        "p50_ms": round(statistics.median(ordered) * 1000, 2),
        "p95_ms": round(ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))] * 1000, 2),
        "max_ms": round(max(ordered) * 1000, 2),
    }


def _meta(db: ReadOnlyDB, path: str) -> dict[str, Any]:
    p = Path(path)
    wal = p.with_name(p.name + "-wal")
    shm = p.with_name(p.name + "-shm")
    return {
        "db_path": str(p),
        "size_bytes": p.stat().st_size,
        "wal_bytes": wal.stat().st_size if wal.is_file() else 0,
        "shm_bytes": shm.stat().st_size if shm.is_file() else 0,
        "sqlite_version": sqlite3.sqlite_version,
        "snapshot_mode": "immutable-ro (WAL is recorded but not applied)",
        "pragma": {
            "page_size": db.execute("PRAGMA page_size")[0][0],
            "page_count": db.execute("PRAGMA page_count")[0][0],
            "freelist_count": db.execute("PRAGMA freelist_count")[0][0],
            "journal_mode": db.execute("PRAGMA journal_mode")[0][0],
        },
        "counts": {
            "documents": db.execute("SELECT COUNT(*) FROM documents")[0][0],
            "families": db.execute("SELECT COUNT(*) FROM document_families")[0][0],
            "members": db.execute("SELECT COUNT(*) FROM document_family_members")[0][0],
            "page_text": db.execute("SELECT COUNT(*) FROM page_text")[0][0],
        },
    }


def build_queries(db: ReadOnlyDB, limit: int = 100) -> list[str]:
    """Build a deterministic, corpus-representative golden query set."""
    queries: list[str] = []
    seen: set[str] = set()

    def add(values: list[str]) -> None:
        for value in values:
            value = value.strip()
            if value and value not in seen:
                seen.add(value)
                queries.append(value)

    add(DOMAIN_TERMS)
    add(PHRASES)
    add(LAYOUT_QUERIES)

    # Real terms sampled from page_text; this avoids a golden set made
    # only of arbitrary file codes.  The sample is deterministic.
    import re
    from collections import Counter

    words: Counter[str] = Counter()
    for (text,) in db.execute(
        "SELECT text_content FROM page_text ORDER BY doc_id, page_number LIMIT 1000"
    ):
        # Только кириллица: английские boilerplate-слова в шапках
        # страниц дают запросы на десятки тысяч совпадений.
        for word in re.findall(r"[А-Яа-яЁё]{5,}", str(text).lower()):
            if word not in STOP_WORDS and not word.isdigit():
                words[word] += 1
    # Средняя частотная полоса: не boilerplate и не уникальный мусор.
    sampled = [
        word
        for word, count in sorted(words.items(), key=lambda item: (-item[1], item[0]))
        if 1 <= count <= 700
    ]
    add(sampled[:35])

    # Stable sample of real document stems.  They exercise codes, A9PK,
    # A9PKS300 and TQR without depending on a random UUID.
    stems = [
        Path(str(row[0]).replace("\\", "/")).stem
        for row in db.execute("SELECT file_path FROM documents ORDER BY doc_id LIMIT 120")
    ]
    add(stems)
    if len(queries) < limit:
        add([f"{term}*" for term in DOMAIN_TERMS])
    if len(queries) < limit:
        add([f"{phrase}*" for phrase in PHRASES])
    if len(queries) < limit:
        add(
            [
                "A9PKS300",
                "A9PK",
                "TQR",
                "AS001",
                "FD001",
                "DTL",
                "GEN",
                "1800",
                "РД",
                "СРО",
            ]
        )
    return queries[:limit]


def _top_result(result: Any) -> dict[str, Any]:
    return {
        "doc_id": result.doc_id,
        "file_name": Path(result.file_path.replace("\\", "/")).name,
        "standard_name": result.standard_name,
        "total_pages": len(result.pages),
        "pages": [page.page_number for page in result.pages[:10]],
    }


def run_baseline(
    db_path: str,
    *,
    limit: int = 100,
    result_limit: int = 10,
    query_timeout: float = 30.0,
    concurrent: int = 8,
) -> dict[str, Any]:
    db = ReadOnlyDB(db_path)
    try:
        started = time.perf_counter()
        output: dict[str, Any] = {
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "meta": _meta(db, db_path),
        }

        queries = build_queries(db, limit)
        backend = FTS5SearchBackend(cast(IDatabase, db))
        golden: list[dict[str, Any]] = []
        for query in queries:
            try:
                elapsed, result = _timed(
                    partial(
                        backend.search_with_count,
                        query,
                        SearchFilters(),
                        limit=result_limit,
                        offset=0,
                    ),
                    query_timeout,
                )
                rows, total = result
                golden.append(
                    {
                        "query": query,
                        "elapsed_ms": round(elapsed * 1000, 2),
                        "total": total,
                        "results": [_top_result(item) for item in rows],
                    }
                )
            except Exception as exc:
                golden.append(
                    {
                        "query": query,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )

        times = [row["elapsed_ms"] for row in golden if "elapsed_ms" in row]
        output["search"] = {
            "queries": len(golden),
            "errors": sum(1 for row in golden if "error" in row),
            "timings": _stats([value / 1000 for value in times]),
            "golden": golden,
        }

        # Empty query: common first-page path.
        empty_elapsed, empty = _timed(
            lambda: backend.search_with_count("", SearchFilters(), limit=result_limit, offset=0),
            query_timeout,
        )
        output["empty_search"] = {
            "elapsed_ms": round(empty_elapsed * 1000, 2),
            "results": len(empty[0]),
            "total": empty[1],
        }

        # Family query: old LIKE versus range.
        sample_family = db.execute(
            "SELECT family_key FROM document_families ORDER BY family_key LIMIT 1"
        )[0][0]
        prefix = "-".join(str(sample_family).split("-")[:3])
        family_sql_like = (
            "SELECT f.family_key, m.doc_id, m.official_revision, d.file_path "
            "FROM document_families f "
            "JOIN document_family_members m ON m.family_id = f.family_id "
            "JOIN documents d ON d.doc_id = m.doc_id "
            "WHERE f.family_key LIKE ? AND m.role = 'official' "
            "ORDER BY f.family_key, m.official_revision"
        )
        family_sql_range = family_sql_like.replace(
            "f.family_key LIKE ? AND m.role = 'official'",
            "f.family_key >= ? AND f.family_key < ? AND m.role = 'official'",
        )
        for name, sql, params in (
            ("like", family_sql_like, (prefix + "-%",)),
            ("range", family_sql_range, (prefix + "-", prefix + ".")),
        ):
            values = []
            for _ in range(3):
                elapsed, _rows = _timed(partial(db.execute, sql, params))
                values.append(elapsed)
            output["family_" + name] = {
                "prefix": prefix,
                "timings": _stats(values),
            }

        # Card/set repository methods on the sample prefix.
        repo = SqliteDocumentCardRepository(cast(IDatabase, db))
        for method, call in (
            ("set_members", lambda: repo.set_members(prefix)),
            ("set_all_members", lambda: repo.set_all_members(prefix)),
            ("set_gen_identifiers", lambda: repo.set_gen_identifiers(prefix)),
        ):
            values = []
            for _ in range(3):
                elapsed, _rows = _timed(call)
                values.append(elapsed)
            output["card_" + method] = _stats(values)

        # Query plans are stored for later regression checks.
        output["plans"] = {
            "family_like": db.execute(
                "EXPLAIN QUERY PLAN " + family_sql_like,
                (prefix + "-%",),
            ),
            "family_range": db.execute(
                "EXPLAIN QUERY PLAN " + family_sql_range,
                (prefix + "-", prefix + "."),
            ),
            "empty_search": db.execute(
                "EXPLAIN QUERY PLAN SELECT doc_id,file_path,last_modified "
                "FROM documents ORDER BY file_path COLLATE NOCASE LIMIT 16"
            ),
        }

        # Bounded concurrent readers.  Each worker owns a read-only
        # connection; no write path is touched.
        import concurrent.futures as cf

        def worker(_index: int) -> list[float]:
            local = ReadOnlyDB(db_path)
            try:
                values = []
                for _ in range(10):
                    elapsed, _rows = _timed(
                        lambda: local.execute(family_sql_range, (prefix + "-", prefix + "."))
                    )
                    values.append(elapsed)
                return values
            finally:
                local.close()

        with cf.ThreadPoolExecutor(max_workers=concurrent) as pool:
            groups = list(pool.map(worker, range(concurrent)))
        concurrent_values = [value for group in groups for value in group]
        output["concurrent_family"] = {
            "readers": concurrent,
            "queries": len(concurrent_values),
            "timings": _stats(concurrent_values),
            "errors": 0,
        }

        output["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        return output
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--queries", type=int, default=100)
    parser.add_argument("--concurrent", type=int, default=8)
    parser.add_argument("--query-timeout", type=float, default=30.0)
    args = parser.parse_args()
    result = run_baseline(
        args.db,
        limit=args.queries,
        concurrent=args.concurrent,
        query_timeout=args.query_timeout,
    )
    Path(args.out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "out": args.out,
                "queries": result["search"]["queries"],
                "errors": result["search"]["errors"],
                "elapsed_seconds": result["elapsed_seconds"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
