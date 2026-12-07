"""Remove bulk DWG text data from the DDS SQLite database.

The DWG text corpus lives in three logical tables:

* ``dwg_text_documents`` - one metrics row per DWG document;
* ``dwg_text_units``    - one row per extracted text unit;
* ``dwg_text_fts``      - FTS5 index over those units.

The script deletes rows only. It does not drop or alter tables, columns,
indexes or the schema version. The only transient schema operation is
dropping/recreating the existing ``dwg_text_units_delete_fts`` trigger in
the same transaction, so FTS maintenance is not performed 37 million times.

Default mode is read-only ``--dry-run``. Use ``--apply --yes`` on the
target only after stopping DDS and taking a backup outside the DB disk.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any

TABLES = ("dwg_text_fts", "dwg_text_units", "dwg_text_documents")
TRIGGER = "dwg_text_units_delete_fts"


def _connect(path: Path, readonly: bool) -> sqlite3.Connection:
    if readonly:
        return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=30)
    return sqlite3.connect(str(path), timeout=60)


def _counts(conn: sqlite3.Connection) -> dict[str, int]:
    result: dict[str, int] = {}
    try:
        result["dwg_text_documents"] = int(
            conn.execute("SELECT COUNT(*) FROM dwg_text_documents").fetchone()[0]
        )
    except sqlite3.Error:
        result["dwg_text_documents"] = -1
    for table, column in (("dwg_text_units", "id"), ("dwg_text_fts", "rowid")):
        try:
            value = conn.execute(f"SELECT COALESCE(MAX({column}), 0) FROM {table}").fetchone()[0]
            result[table] = int(value or 0)
        except sqlite3.Error:
            result[table] = -1
    return result


def _schema(conn: sqlite3.Connection) -> dict[str, str]:
    rows = conn.execute(
        "SELECT type, name, COALESCE(sql, '') FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
    ).fetchall()
    return {f"{kind}:{name}": sql for kind, name, sql in rows}


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
        (table,),
    ).fetchone() is not None


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _format_bytes(value: int) -> str:
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{value} B"


def _report(path: Path, conn: sqlite3.Connection) -> dict[str, Any]:
    before = _counts(conn)
    return {
        "db": str(path),
        "size_bytes": _size(path),
        "size": _format_bytes(_size(path)),
        "tables": before,
        "schema_entries": len(_schema(conn)),
        "freelist_pages": int(conn.execute("PRAGMA freelist_count").fetchone()[0]),
        "page_count": int(conn.execute("PRAGMA page_count").fetchone()[0]),
        "page_size": int(conn.execute("PRAGMA page_size").fetchone()[0]),
    }


def _delete_all(conn: sqlite3.Connection) -> None:
    trigger = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?", (TRIGGER,)
    ).fetchone()
    trigger_sql = str(trigger[0]) if trigger and trigger[0] else ""
    if trigger_sql:
        conn.execute(f"DROP TRIGGER {TRIGGER}")
    conn.execute("DELETE FROM dwg_text_fts")
    conn.execute("DELETE FROM dwg_text_units")
    conn.execute("DELETE FROM dwg_text_documents")
    if trigger_sql:
        conn.execute(trigger_sql)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Purge DWG text tables from DDS SQLite")
    parser.add_argument("--db", required=True, help="path to dds_database.db")
    parser.add_argument(
        "--apply", action="store_true", help="perform deletion (default is dry-run)"
    )
    parser.add_argument("--yes", action="store_true", help="confirm --apply")
    parser.add_argument(
        "--no-vacuum", action="store_true", help="delete rows but do not reclaim file space"
    )
    args = parser.parse_args(argv)

    path = Path(args.db).expanduser().resolve()
    if not path.is_file():
        print(f"ERROR: database not found: {path}", file=sys.stderr)
        return 2
    if args.apply and not args.yes:
        print("ERROR: --apply requires --yes", file=sys.stderr)
        return 2

    lock = Path(str(path) + ".instance.lock")
    if args.apply and lock.exists():
        print(f"ERROR: DDS instance lock exists, stop DDS first: {lock}", file=sys.stderr)
        return 3

    readonly = not args.apply
    conn = _connect(path, readonly)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        missing = [table for table in TABLES if not _table_exists(conn, table)]
        if missing:
            print(f"ERROR: missing DWG text tables: {', '.join(missing)}", file=sys.stderr)
            return 4
        before = _report(path, conn)
        print(json.dumps({"mode": "dry-run" if readonly else "apply", "before": before}, ensure_ascii=False, indent=2))
        if readonly:
            return 0

        free = shutil.disk_usage(path.parent).free
        estimated = max(before["size_bytes"], 1) * 2
        if not args.no_vacuum and free < estimated:
            print(
                f"ERROR: not enough free space for VACUUM: need ~{_format_bytes(estimated)}, "
                f"free {_format_bytes(free)}",
                file=sys.stderr,
            )
            return 5

        schema_before = _schema(conn)
        started = time.monotonic()
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        try:
            _delete_all(conn)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise

        schema_after = _schema(conn)
        if schema_before != schema_after:
            print("ERROR: schema changed unexpectedly", file=sys.stderr)
            return 6
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if not args.no_vacuum:
            print("VACUUM: reclaiming space (this can take a long time)...", file=sys.stderr)
            conn.execute("VACUUM")
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")

        after = _report(path, conn)
        after["elapsed_seconds"] = round(time.monotonic() - started, 1)
        after["schema_entries"] = len(schema_after)
        print(
            json.dumps(
                {
                    "mode": "apply",
                    "before": before,
                    "after": after,
                    "deleted": {
                        table: before["tables"].get(table, -1)
                        for table in TABLES
                    },
                    "schema_unchanged": True,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
