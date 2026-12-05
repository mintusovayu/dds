"""Builds the tag evidence index (tag_entity/tag_evidence)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dds_core.application.tag_lookup_service import TagLookupService
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_tag_repository import SqliteTagRepository


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    args = parser.parse_args()
    db = SQLiteAdapter(str(args.db))
    try:
        DatabaseManager(db).ensure_all()
        service = TagLookupService(SqliteTagRepository(db))
        count = service.rebuild()
        print(json.dumps({"tags": count, **service.stats()}, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    main()
