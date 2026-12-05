"""SQLite-хранилище пользователей и сессий для multi-worker."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any


class SqliteAuthStore:
    """Общий auth-store в отдельном SQLite-файле.

    Файл не является основной БД DDS и не меняет её схему.
    """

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
            CREATE TABLE IF NOT EXISTS auth_users (
                username TEXT PRIMARY KEY,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                role TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                role TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                is_auto INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_auth_sessions_expires
                ON auth_sessions(expires_at);
            """
        )
        self._conn.commit()
        try:
            self._path.chmod(0o600)
        except OSError:
            pass

    def get_user(self, username: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT username,password_hash,salt,role FROM auth_users WHERE username=?",
                (username,),
            ).fetchone()
        if row is None:
            return None
        return {
            "username": row[0],
            "password_hash": row[1],
            "salt": row[2],
            "role": row[3],
        }

    def put_user(self, username: str, values: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO auth_users"
                "(username,password_hash,salt,role) VALUES(?,?,?,?)",
                (
                    username,
                    str(values["password_hash"]),
                    str(values["salt"]),
                    str(values["role"]),
                ),
            )
            self._conn.commit()

    def delete_user(self, username: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM auth_users WHERE username=?", (username,))
            self._conn.commit()

    def users(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT username,password_hash,salt,role FROM auth_users"
            ).fetchall()
        return {
            row[0]: {
                "username": row[0],
                "password_hash": row[1],
                "salt": row[2],
                "role": row[3],
            }
            for row in rows
        }

    def get_session(self, token: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT token,username,role,created_at,expires_at,is_auto "
                "FROM auth_sessions WHERE token=?",
                (token,),
            ).fetchone()
        if row is None:
            return None
        return {
            "token": row[0],
            "username": row[1],
            "role": row[2],
            "created_at": row[3],
            "expires_at": row[4],
            "is_auto": bool(row[5]),
        }

    def put_session(self, token: str, values: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO auth_sessions"
                "(token,username,role,created_at,expires_at,is_auto)"
                " VALUES(?,?,?,?,?,?)",
                (
                    token,
                    str(values["username"]),
                    str(values["role"]),
                    float(values["created_at"]),
                    float(values["expires_at"]),
                    1 if values.get("is_auto") else 0,
                ),
            )
            self._conn.commit()

    def delete_session(self, token: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM auth_sessions WHERE token=?", (token,))
            self._conn.commit()

    def sessions(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT token,username,role,created_at,expires_at,is_auto FROM auth_sessions"
            ).fetchall()
        return {
            row[0]: {
                "token": row[0],
                "username": row[1],
                "role": row[2],
                "created_at": row[3],
                "expires_at": row[4],
                "is_auto": bool(row[5]),
            }
            for row in rows
        }

    def cleanup_sessions(self, now: float) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (now,))
            self._conn.commit()
            return int(cur.rowcount or 0)

    def close(self) -> None:
        with self._lock:
            self._conn.close()
