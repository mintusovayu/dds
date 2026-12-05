"""Offline schema 30 -> 31 migration: trigram tag search.

Usage:
    python tools/migrate_v31.py --db /path/dds_database.db --apply
    python tools/migrate_v31.py --db ... --apply --vacuum

Never changes a database without ``--apply``. A compressed backup is
created before migration.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION, DatabaseManager  # noqa: E402
from dds_core.infrastructure.database_backup import create_compressed_backup  # noqa: E402
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter  # noqa: E402


def _db_info(path: Path) -> dict:
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        version = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
        return {
            "schema_version": int(version[0] or 0) if version else 0,
            "size_bytes": path.stat().st_size,
        }
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DDS schema v31 migration")
    parser.add_argument("--db", required=True, help="path to dds_database.db")
    parser.add_argument("--backup-dir", default="", help="backup directory")
    parser.add_argument("--apply", action="store_true", help="actually migrate")
    parser.add_argument("--vacuum", action="store_true", help="VACUUM after migration")
    args = parser.parse_args(argv)

    path = Path(args.db).resolve()
    if not path.is_file():
        parser.error(f"database not found: {path}")
    before = _db_info(path)
    if before["schema_version"] != 30:
        print(
            json.dumps(
                {
                    "ok": False,
                    "reason": "expected schema 30",
                    "before": before,
                    "target": CURRENT_SCHEMA_VERSION,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2
    if not args.apply:
        print(json.dumps({"ok": True, "dry_run": True, "before": before}, ensure_ascii=False, indent=2))
        return 0

    backup_dir = Path(args.backup_dir) if args.backup_dir else path.parent / "backups"
    backup = create_compressed_backup(str(path), str(backup_dir))
    print(json.dumps({"backup": backup}, ensure_ascii=False, indent=2))

    db = SQLiteAdapter(str(path))
    try:
        DatabaseManager(db).migrate(progress=lambda version, detail: print(f"v{version}: {detail}"))
        after_schema = int(db.execute("SELECT MAX(version) FROM schema_version")[0][0])
        tags = int(db.execute("SELECT COUNT(*) FROM tag_entity")[0][0])
        tag_fts = int(db.execute("SELECT COUNT(*) FROM tag_search_fts")[0][0])
    finally:
        db.close()

    if args.vacuum:
        started = time.monotonic()
        conn = sqlite3.connect(str(path))
        try:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("VACUUM")
        finally:
            conn.close()
        vacuum_seconds = round(time.monotonic() - started, 3)
    else:
        vacuum_seconds = 0.0

    after_size = path.stat().st_size
    after = {
        "schema_version": after_schema,
        "tags": tags,
        "tag_fts": tag_fts,
        "size_bytes": after_size,
        "freed_bytes": before["size_bytes"] - after_size,
        "vacuum_seconds": vacuum_seconds,
    }
    ok = after_schema == CURRENT_SCHEMA_VERSION and tags == tag_fts
    print(json.dumps({"ok": ok, "after": after}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
