"""Полная перестройка индекса идентификаторов из page_text."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_identifier_indexer import (
    SqliteIdentifierIndexer,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Построение индекса идентификаторов")
    parser.add_argument("--db", required=True)
    parser.add_argument("--batch-size", type=int, default=500)
    args = parser.parse_args()

    db = SQLiteAdapter(args.db)
    try:
        DatabaseManager(db).ensure_all()
        indexer = SqliteIdentifierIndexer(db, batch_size=args.batch_size)
        total = indexer.rebuild()
        print(f"identifiers={total}", flush=True)
    finally:
        db.close()


if __name__ == "__main__":
    main()
