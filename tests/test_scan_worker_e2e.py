"""E2E: отдельный scan-worker → outbox."""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _write_pdf(path: Path) -> None:
    import pymupdf

    doc = pymupdf.open()
    try:
        page = doc.new_page(width=595, height=842)
        page.insert_text((50, 100), "DDS synthetic scan worker PDF", fontsize=12)
        doc.save(str(path))
    finally:
        doc.close()


def test_scan_worker_command_to_outbox(tmp_path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    _write_pdf(docs / "test.pdf")
    config = {
        "dds": {
            "db_path": str(tmp_path / "db.sqlite"),
            "rd_directory": str(docs),
            "modules_directory": str(tmp_path / "modules"),
            "host": "127.0.0.1",
            "port": 8769,
            "log_directory": str(tmp_path / "logs"),
            "reference_data_path": str(
                (ROOT / "docs" / "default_references.json").resolve()
            ),
        },
        "modules": {},
        "auth": {
            "users": [
                {
                    "username": "admin",
                    "password": "SecurePass1234!",
                    "role": "admin",
                }
            ],
            "session_ttl_seconds": 60,
            "auto_login": {
                "enabled": False,
                "allowed_networks": [],
                "ip_user_map": {},
            },
        },
    }
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")

    commands_path = tmp_path / "db.sqlite.scan_commands.sqlite"
    events_path = tmp_path / "db.sqlite.scan_events.sqlite"
    con = sqlite3.connect(commands_path)
    con.execute(
        "CREATE TABLE IF NOT EXISTS scan_commands("
        "id INTEGER PRIMARY KEY AUTOINCREMENT,action TEXT,status TEXT,"
        "created_at REAL,claimed_at REAL,completed_at REAL,error TEXT)"
    )
    con.execute(
        "INSERT INTO scan_commands(action,status,created_at) VALUES('start','pending',?)",
        (time.time(),),
    )
    con.commit()
    con.close()

    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)
    proc = subprocess.Popen(
        [sys.executable, "-m", "dds_web.bootstrap.scan_worker", "--config", str(config_path)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 120
        status = ""
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            if commands_path.exists():
                con = sqlite3.connect(commands_path)
                row = con.execute(
                    "SELECT status FROM scan_commands ORDER BY id DESC LIMIT 1"
                ).fetchone()
                con.close()
                status = str(row[0]) if row else ""
                if status == "done":
                    break
            time.sleep(0.5)
        assert status == "done", (status, proc.poll(), proc.stderr.read()[-2000:])
        assert events_path.exists()
        con = sqlite3.connect(events_path)
        types = [str(row[0]) for row in con.execute("SELECT event_type FROM scan_events")]
        con.close()
        assert "scan.completed" in types
        assert "scan.secondary.completed" in types
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
