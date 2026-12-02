"""Read-only p50/p95 probe for search and tag queries.

Usage:
    python tools/load_probe.py --db path/to/dds.db --query гидро
    python tools/load_probe.py --db ... --tag 1550 --iterations 20
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dds_core.domain.models import SearchFilters  # noqa: E402
from dds_core.infrastructure.database import DatabaseManager  # noqa: E402
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend  # noqa: E402
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter  # noqa: E402
from dds_core.infrastructure.sqlite_tag_repository import SqliteTagRepository  # noqa: E402


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return ordered[index]


def main() -> int:
    parser = argparse.ArgumentParser(description="DDS read-only load probe")
    parser.add_argument("--db", required=True)
    parser.add_argument("--query", action="append", default=[])
    parser.add_argument("--tag", action="append", default=[])
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--limit", type=int, default=50)
    args = parser.parse_args()

    path = Path(args.db)
    if not path.is_file():
        parser.error(f"database not found: {path}")
    db = SQLiteAdapter(str(path))
    try:
        status = DatabaseManager(db).index_status()
        print(f"schema={DatabaseManager(db).get_schema_version()} parity={not status.requires_reindex}")
        backend = FTS5SearchBackend(db)
        for query in args.query:
            times = []
            for _ in range(args.iterations):
                started = time.perf_counter()
                results, total = backend.search_with_count(
                    query,
                    SearchFilters(),
                    limit=args.limit,
                )
                times.append((time.perf_counter() - started) * 1000)
            print(
                f"search {query!r} total={total} results={len(results)} "
                f"p50={statistics.median(times):.1f}ms p95={_percentile(times, 0.95):.1f}ms"
            )
        repo = SqliteTagRepository(db)
        for tag in args.tag:
            times = []
            for _ in range(args.iterations):
                started = time.perf_counter()
                items, total = repo.search_tags(tag, limit=args.limit)
                times.append((time.perf_counter() - started) * 1000)
            print(
                f"tag {tag!r} total={total} items={len(items)} "
                f"p50={statistics.median(times):.1f}ms p95={_percentile(times, 0.95):.1f}ms"
            )
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
