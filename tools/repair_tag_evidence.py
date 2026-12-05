"""Repairs tag evidence for documents that have none.

The fallback extractor in 1.1.72 limited snippets per tag globally, so
later revisions of a document could end up with no evidence even though
their page text contains the same tags.

The utility processes candidates in bounded batches, prints progress and
commits each batch. It does not clear tag_doc_state globally, so an
interrupted run can be restarted safely.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.tag_lookup_service import TagLookupService
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_tag_repository import SqliteTagRepository

CANDIDATE_SQL = (
    "SELECT d.doc_id FROM documents d "
    "WHERE NOT EXISTS (SELECT 1 FROM tag_evidence e "
    "WHERE e.doc_id = d.doc_id) "
    "ORDER BY d.doc_id"
)


def _count_evidence(db: SQLiteAdapter) -> int:
    rows = db.execute("SELECT count(*) FROM tag_evidence")
    return int(rows[0][0]) if rows else 0


def _format_eta(seconds: float) -> str:
    if seconds <= 0:
        return "00:00"
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _process_batch(service: TagLookupService, doc_ids: list[str]) -> int:
    return service.refresh_incremental(set(doc_ids))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument(
        "--batch-size",
        type=int,
        default=250,
        help="documents per transaction (default: 250)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="process at most N candidate documents (0 = all)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="only count candidates, do not write",
    )
    args = parser.parse_args(argv)
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    if args.limit < 0:
        parser.error("--limit must be non-negative")
    if not args.db.exists():
        print(f"DB not found: {args.db}", file=sys.stderr, flush=True)
        return 2

    db = SQLiteAdapter(str(args.db))
    started = time.monotonic()
    processed = 0
    failed = 0
    total = 0
    try:
        print("Проверка схемы и подготовка tag-индекса…", flush=True)
        DatabaseManager(db).ensure_all()
        service = TagLookupService(SqliteTagRepository(db))
        print("Поиск документов без tag_evidence…", flush=True)
        candidates = [str(row[0]) for row in db.execute(CANDIDATE_SQL)]
        if args.limit:
            candidates = candidates[: args.limit]
        total = len(candidates)
        print(
            f"Кандидатов: {total}; batch_size={args.batch_size}; "
            f"dry_run={args.dry_run}",
            flush=True,
        )
        if args.dry_run or not candidates:
            print(
                json.dumps(
                    {
                        "candidates": total,
                        "processed": 0,
                        "failed": 0,
                        "evidence": _count_evidence(db),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            return 0

        before_evidence = _count_evidence(db)
        for start in range(0, total, args.batch_size):
            batch = candidates[start : start + args.batch_size]
            try:
                _process_batch(service, batch)
            except KeyboardInterrupt:
                raise
            except Exception as exc:  # pragma: no cover - defensive
                print(
                    f"  batch {start + 1}-{start + len(batch)}: ошибка: {exc}; "
                    "повторяю по одному документу",
                    file=sys.stderr,
                    flush=True,
                )
                for doc_id in batch:
                    try:
                        _process_batch(service, [doc_id])
                    except Exception as single_exc:  # pragma: no cover
                        failed += 1
                        print(
                            f"  doc {doc_id}: ошибка: {single_exc}",
                            file=sys.stderr,
                            flush=True,
                        )
            processed += len(batch)
            elapsed = max(time.monotonic() - started, 0.001)
            rate = processed / elapsed
            remaining = total - processed
            eta = remaining / rate if rate > 0 else 0
            evidence = _count_evidence(db)
            print(
                f"[{processed}/{total}] {rate:0.1f} docs/s  "
                f"ETA {_format_eta(eta)}  evidence={evidence}  failed={failed}",
                flush=True,
            )

        summary = {
            "candidates": total,
            "processed": processed,
            "failed": failed,
            "evidence_added": _count_evidence(db) - before_evidence,
            "evidence_total": _count_evidence(db),
            "elapsed_seconds": round(time.monotonic() - started, 1),
        }
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        return 0 if failed == 0 else 1
    except KeyboardInterrupt:
        elapsed = round(time.monotonic() - started, 1)
        print(
            json.dumps(
                {
                    "interrupted": True,
                    "candidates": total,
                    "processed": processed,
                    "failed": failed,
                    "elapsed_seconds": elapsed,
                    "note": "обработанные пачки уже зафиксированы; "
                    "повторный запуск продолжит с оставшихся",
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        return 130
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
