"""SQLite append-only журнал scan-событий."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any


class SqliteScanEventStore:
    """Отдельный SQLite-файл для событий сканирования."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self._path),
            timeout=30,
            check_same_thread=False,
        )
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS scan_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT NOT NULL,
                payload TEXT NOT NULL,
                created_at REAL NOT NULL DEFAULT (unixepoch('subsec'))
            );
            CREATE INDEX IF NOT EXISTS idx_scan_events_id
                ON scan_events(id);
            """
        )
        self._conn.commit()
        try:
            self._path.chmod(0o600)
        except OSError:
            pass

    def append(self, event_type: str, payload: dict[str, Any]) -> int:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO scan_events(event_type,payload) VALUES(?,?)",
                (event_type, body),
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)

    def fetch_after(
        self,
        cursor: int,
        limit: int = 100,
    ) -> list[tuple[int, str, dict[str, Any]]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id,event_type,payload FROM scan_events WHERE id>? ORDER BY id LIMIT ?",
                (cursor, limit),
            ).fetchall()
        return [(int(row[0]), str(row[1]), json.loads(row[2])) for row in rows]

    def max_id(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COALESCE(MAX(id),0) FROM scan_events").fetchone()
        return int(row[0] or 0) if row is not None else 0

    def delete_older_than(self, seconds: float) -> int:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM scan_events WHERE created_at < unixepoch('subsec') - ?",
                (seconds,),
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def delete_before(self, event_id: int) -> int:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM scan_events WHERE id<?",
                (event_id,),
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
