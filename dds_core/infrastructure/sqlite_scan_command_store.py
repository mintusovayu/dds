"""SQLite-очередь scan-команд."""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class SqliteScanCommandStore:
    """Очередь start/cancel в отдельном SQLite-файле."""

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
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS scan_commands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at REAL NOT NULL,
                claimed_at REAL,
                completed_at REAL,
                error TEXT NOT NULL DEFAULT '',
                idempotency_key TEXT NOT NULL DEFAULT '',
                claimed_by TEXT NOT NULL DEFAULT '',
                lease_expires_at REAL
            );
            CREATE INDEX IF NOT EXISTS idx_scan_commands_status
                ON scan_commands(status,id);
            """
        )
        self._migrate_columns()
        self._conn.commit()
        try:
            self._path.chmod(0o600)
        except OSError:
            pass

    def _migrate_columns(self) -> None:
        columns = {
            str(row[1])
            for row in self._conn.execute("PRAGMA table_info(scan_commands)")
        }
        for name, ddl in (
            ("idempotency_key", "ALTER TABLE scan_commands ADD COLUMN idempotency_key TEXT NOT NULL DEFAULT ''"),
            ("claimed_by", "ALTER TABLE scan_commands ADD COLUMN claimed_by TEXT NOT NULL DEFAULT ''"),
            ("lease_expires_at", "ALTER TABLE scan_commands ADD COLUMN lease_expires_at REAL"),
        ):
            if name not in columns:
                self._conn.execute(ddl)

    def enqueue(self, action: str, idempotency_key: str = "") -> int:
        """Enqueues a command; pending/claimed start is coalesced.

        A second start does not create a second full scan. The same
        idempotency key always returns the existing command id.
        """
        if action not in {"start", "cancel"}:
            raise ValueError(f"Неизвестная scan-команда: {action}")
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                if idempotency_key:
                    row = self._conn.execute(
                        "SELECT id FROM scan_commands WHERE idempotency_key=? AND action=? "
                        "ORDER BY id DESC LIMIT 1",
                        (idempotency_key, action),
                    ).fetchone()
                    if row is not None:
                        self._conn.commit()
                        return int(row[0])
                if action == "start":
                    row = self._conn.execute(
                        "SELECT id FROM scan_commands WHERE action='start' "
                        "AND status IN ('pending','claimed') ORDER BY id LIMIT 1"
                    ).fetchone()
                    if row is not None:
                        self._conn.commit()
                        return int(row[0])
                if action == "cancel":
                    row = self._conn.execute(
                        "SELECT id FROM scan_commands WHERE action='cancel' "
                        "AND status='pending' ORDER BY id LIMIT 1"
                    ).fetchone()
                    if row is not None:
                        self._conn.commit()
                        return int(row[0])
                cur = self._conn.execute(
                    "INSERT INTO scan_commands(action,created_at,idempotency_key) "
                    "VALUES(?,?,?)",
                    (action, time.time(), idempotency_key),
                )
                self._conn.commit()
                return int(cur.lastrowid or 0)
            except Exception:
                self._conn.rollback()
                raise

    def cancel_pending_start(self) -> bool:
        """Cancels a start that has not begun yet; returns True if found."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE scan_commands SET status='cancelled',completed_at=?,"
                "error='cancelled before start' "
                "WHERE action='start' AND status='pending'",
                (time.time(),),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def has_pending_start(self) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM scan_commands WHERE action='start' "
                "AND status='pending' LIMIT 1"
            ).fetchone()
            return row is not None

    def claim_next(
        self, worker_id: str = "", lease_seconds: float = 60.0
    ) -> dict[str, Any] | None:
        now = time.time()
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                # Recover commands whose worker died before completion.
                self._conn.execute(
                    "UPDATE scan_commands SET status='pending', claimed_by='', "
                    "lease_expires_at=NULL WHERE status='claimed' "
                    "AND COALESCE(lease_expires_at, 0) < ?",
                    (now,),
                )
                row = self._conn.execute(
                    "SELECT id,action FROM scan_commands WHERE status='pending' "
                    "ORDER BY id LIMIT 1"
                ).fetchone()
                if row is None:
                    self._conn.commit()
                    return None
                self._conn.execute(
                    "UPDATE scan_commands SET status='claimed',claimed_at=?,"
                    "claimed_by=?,lease_expires_at=? WHERE id=?",
                    (now, worker_id, now + lease_seconds, row[0]),
                )
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        return {"id": int(row[0]), "action": str(row[1])}

    def extend_lease(
        self, command_id: int, worker_id: str, lease_seconds: float = 60.0
    ) -> bool:
        """Extends a claimed command lease while its worker is alive."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE scan_commands SET lease_expires_at=? "
                "WHERE id=? AND status='claimed' AND claimed_by=?",
                (time.time() + lease_seconds, command_id, worker_id),
            )
            self._conn.commit()
            return cur.rowcount > 0

    def complete(
        self,
        command_id: int,
        *,
        status: str,
        error: str = "",
    ) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE scan_commands SET status=?,completed_at=?,error=? WHERE id=?",
                (status, time.time(), error, command_id),
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()
