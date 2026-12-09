"""Real backup/restore flow for supervisor on a temporary DB."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_web.bootstrap.supervisor import SupervisorState, _Handler


class _Child(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.end_headers()

    def log_message(self, *_args) -> None:
        return


def _port() -> int:
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait(predicate, timeout: float = 20.0) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.1)
    raise AssertionError("timeout")


def test_supervisor_backup_restore_roundtrip(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DDS_SUPERVISOR_ACTION_TOKEN", "secret")
    db = tmp_path / "dds.db"
    adapter = SQLiteAdapter(str(db))
    try:
        DatabaseManager(adapter).ensure_all()
        adapter.execute_write("CREATE TABLE IF NOT EXISTS t(v TEXT)")
        adapter.execute_write("INSERT INTO t VALUES ('original')")
    finally:
        adapter.close()
    child = ThreadingHTTPServer(("127.0.0.1", _port()), _Child)
    threading.Thread(target=child.serve_forever, daemon=True).start()
    state = SupervisorState(tmp_path / "status.json", child.server_address[1])
    state.db_path = str(db)
    _Handler.supervisor = state
    server = ThreadingHTTPServer(("127.0.0.1", _port()), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def post(path: str, body: dict | None = None) -> int:
        data = json.dumps(body or {}).encode()
        request = urllib.request.Request(
            base + path,
            data=data,
            method="POST",
            headers={
                "X-DDS-Supervisor-Token": "secret",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                return response.status
        except urllib.error.HTTPError as exc:
            return exc.code

    try:
        assert post("/api/bootstrap/backup") == 202
        _wait(lambda: not state.action)
        backups = sorted((tmp_path / "backups").glob("dds_backup_*.db.xz"))
        assert backups
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE t SET v='changed'")
            conn.commit()
        assert post(
            "/api/bootstrap/restore",
            {"backup_path": str(backups[0]), "confirm": True},
        ) == 202
        _wait(lambda: not state.action)
        assert state.action_message == "готово", state.action_message
        with sqlite3.connect(db) as conn:
            assert conn.execute("SELECT v FROM t").fetchone()[0] == "original"
    finally:
        server.shutdown()
        server.server_close()
        child.shutdown()
        child.server_close()
