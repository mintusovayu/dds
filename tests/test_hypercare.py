"""Hypercare: проверки и scheduled backup."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from tools.dds_backup_job import main as backup_job
from tools.dds_hypercare import check_once, evaluate


def test_evaluate_healthy_and_unhealthy() -> None:
    healthy = evaluate(
        health={"status": "ok"},
        ready={"status": "ready"},
        metrics={
            "database": {"exists": True},
            "backup": {"age_hours": 2},
            "alerts": [],
        },
        search_total=10,
        min_results=1,
        max_backup_age_hours=36,
    )
    assert healthy["ok"]
    stale = evaluate(
        health={"status": "ok"},
        ready={"status": "ready"},
        metrics={
            "database": {"exists": True},
            "backup": {"age_hours": 50},
            "alerts": [],
        },
        search_total=10,
        min_results=1,
        max_backup_age_hours=36,
    )
    assert not stale["ok"]
    assert any("backup" in item for item in stale["errors"])


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        payload = {"status": "ok"} if self.path == "/api/healthz" else {"status": "ready"}
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        return


def test_check_once_public_endpoints() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = check_once(
            base_url=f"http://127.0.0.1:{server.server_port}",
            username="",
            password="",
            query="",
            min_results=0,
            max_backup_age_hours=36,
            timeout=2,
        )
    finally:
        server.shutdown()
        server.server_close()
    assert result["ok"] is True
    assert result["health"]["status"] == "ok"
    assert result["ready"]["status"] == "ready"


def test_scheduled_backup_job(tmp_path: Path) -> None:
    db = tmp_path / "dds.db"
    adapter = SQLiteAdapter(str(db))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"dds": {"db_path": str(db), "backup_keep": 3}}),
        encoding="utf-8",
    )
    assert backup_job(["--config", str(config)]) == 0
    assert list((tmp_path / "backups").glob("dds_backup_*.db.xz"))
