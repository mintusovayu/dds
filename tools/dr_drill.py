"""DR drill: backup → повреждение → restore → проверка.

Запуск:
    .venv/bin/python tools/dr_drill.py --workdir /tmp/dds-dr
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dds_core.infrastructure.database import DatabaseManager  # noqa: E402
from dds_core.infrastructure.database_backup import create_compressed_backup  # noqa: E402
from dds_core.infrastructure.database_diagnostics import inspect_database  # noqa: E402
from dds_core.infrastructure.database_recovery import restore_from_backup  # noqa: E402
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--workdir", default="/tmp/dds-dr")
    parser.add_argument(
        "--force",
        action="store_true",
        help="allow deleting a non-empty workdir",
    )
    args = parser.parse_args(argv)
    work = Path(args.workdir).resolve()
    if work.exists() and any(work.iterdir()) and not args.force:
        print(
            f"ERROR: workdir is not empty: {work}; use --force to replace it",
            file=sys.stderr,
        )
        return 2
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    db = work / "dds_base" / "dds.db"
    db.parent.mkdir()
    adapter = SQLiteAdapter(str(db))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write(
            "INSERT INTO documents (doc_id,file_path,file_hash,file_size,"
            "page_count,indexed_at,last_modified) VALUES "
            "('d','a.pdf','h',1,1,'','')"
        )
    finally:
        adapter.close()
    started = time.perf_counter()
    backup = create_compressed_backup(str(db), str(work / "dds_base" / "backups"))
    backup_ms = (time.perf_counter() - started) * 1000
    sidecar = Path(str(db) + ".scan_events.sqlite")
    sidecar.write_bytes(b"stale")
    auth = Path(str(db) + ".auth.sqlite")
    auth.write_bytes(b"auth")
    # Имитируем повреждение/потерю active БД.
    db.unlink()
    started = time.perf_counter()
    restored = restore_from_backup(str(db), backup["backup"])
    restore_ms = (time.perf_counter() - started) * 1000
    info = inspect_database(str(db), deep=True)
    doc_count = 0
    conn = sqlite3.connect(db)
    try:
        doc_count = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    finally:
        conn.close()
    result = {
        "ok": bool(
            restored.get("restored")
            and info.get("quick_check") == "ok"
            and doc_count == 1
            and not sidecar.exists()
            and auth.exists()
        ),
        "backup_ms": round(backup_ms, 3),
        "restore_ms": round(restore_ms, 3),
        "documents": doc_count,
        "quick_check": info.get("quick_check"),
        "removed_sidecars": restored.get("removed_sidecars", []),
        "auth_preserved": auth.exists(),
        "backup": backup,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
