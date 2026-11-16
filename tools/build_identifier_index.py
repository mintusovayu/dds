"""Заполнение индекса идентификаторов из page_text (без чтения PDF)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.identifier_extraction import extract_identifiers
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter


def build(db_path: str, batch_size: int = 500) -> None:
    """Строит identifier index из уже сохранённого page_text."""
    db = SQLiteAdapter(db_path)
    DatabaseManager(db).ensure_all()
    db.execute_write("DELETE FROM identifier_fts")
    db.execute_write("DELETE FROM document_identifiers")
    rows = db.execute(
        "SELECT rowid, doc_id, page_number, text_content "
        "FROM page_text ORDER BY rowid"
    )
    started = time.monotonic()
    batch: list[tuple] = []
    total = 0
    for i, (_, doc_id, page_number, text) in enumerate(rows, 1):
        seen_skeletons: set[str] = set()
        for candidate in extract_identifiers(str(text)):
            if candidate.skeleton in seen_skeletons:
                continue
            seen_skeletons.add(candidate.skeleton)
            batch.append(
                (
                    str(doc_id),
                    int(page_number),
                    candidate.start,
                    candidate.end,
                    candidate.original,
                    candidate.skeleton,
                    candidate.features,
                )
            )
        if len(batch) >= batch_size:
            db.execute_write_many(
                [
                    (
                        "INSERT OR IGNORE INTO document_identifiers "
                        "(doc_id, page_number, start_offset, end_offset, "
                        " original, skeleton, features) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        item,
                    )
                    for item in batch
                ]
            )
            total += len(batch)
            batch.clear()
        if i % 20000 == 0:
            print(f"pages={i} identifiers={total}", flush=True)
    if batch:
        db.execute_write_many(
            [
                (
                    "INSERT OR IGNORE INTO document_identifiers "
                    "(doc_id, page_number, start_offset, end_offset, "
                    " original, skeleton, features) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    item,
                )
                for item in batch
            ]
        )
        total += len(batch)
    db.execute_write(
        "INSERT INTO identifier_fts(rowid, skeleton, identifier_id, doc_id, page_number) "
        "SELECT identifier_id, skeleton, identifier_id, doc_id, page_number "
        "FROM document_identifiers"
    )
    print(
        f"identifiers={db.execute('SELECT count(*) FROM document_identifiers')[0][0]} "
        f"fts={db.execute('SELECT count(*) FROM identifier_fts')[0][0]} "
        f"elapsed={time.monotonic() - started:.1f}s",
        flush=True,
    )
    db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Построение индекса идентификаторов")
    parser.add_argument("--db", required=True)
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args()
    db = SQLiteAdapter(args.db)
    DatabaseManager(db).ensure_all()
    db.close()
    build(args.db, args.batch_size)


if __name__ == "__main__":
    main()
