"""Live scan-worker process against a real SQLite command queue."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_scan_command_store import SqliteScanCommandStore
from dds_core.infrastructure.sqlite_scan_state_repository import (
    SqliteScanStateRepository,
)


def _wait_for_file(path: Path, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            time.sleep(1.0)
            return
        time.sleep(0.2)
    raise AssertionError(f"file did not appear: {path}")


def test_scan_worker_runs_start_command(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "dds.db"
    rd_dir = tmp_path / "rd"
    modules_dir = tmp_path / "modules"
    rd_dir.mkdir()
    modules_dir.mkdir()
    reference = Path("docs/default_references.json").resolve()
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "dds": {
                    "db_path": str(db_path),
                    "rd_directory": str(rd_dir),
                    "modules_directory": str(modules_dir),
                    "host": "127.0.0.1",
                    "port": 8766,
                    "reference_data_path": str(reference),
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
                    "auto_login": {"enabled": False, "allowed_networks": [], "ip_user_map": {}},
                },
            }
        ),
        encoding="utf-8",
    )
    command_store_path = f"{db_path}.scan_commands.sqlite"
    store = SqliteScanCommandStore(command_store_path)
    command_id = store.enqueue("start")
    store.close()

    monkeypatch.delenv("DDS_DB_PATH_OVERRIDE", raising=False)
    monkeypatch.delenv("DDS_DB_DEGRADED_REASON", raising=False)
    monkeypatch.delenv("DDS_RECOVERY_SOURCE", raising=False)
    monkeypatch.setenv("DDS_CONFIG", str(config_path))
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path.cwd())
    process = subprocess.Popen(
        [sys.executable, "-m", "dds_web.bootstrap.scan_worker", "--config", str(config_path)],
        cwd=Path.cwd(),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 20
        status = ""
        while time.monotonic() < deadline:
            if process.poll() is not None:
                output = process.stdout.read() if process.stdout else ""
                raise AssertionError(f"worker exited early: {output[-2000:]}")
            try:
                check = SqliteScanCommandStore(command_store_path)
                row = check._conn.execute(
                    "SELECT status FROM scan_commands WHERE id=?", (command_id,)
                ).fetchone()
                check.close()
                status = str(row[0]) if row else ""
            except Exception:
                status = ""
            if status in {"done", "failed"}:
                break
            time.sleep(0.2)
        assert status == "done", status
        db = SQLiteAdapter(str(db_path))
        try:
            state = SqliteScanStateRepository(db).last_scan_state()
            assert state is not None
            assert state[2] == "completed"
        finally:
            db.close()

        # Real web app over the same SQLite DB; queue is disabled for
        # this process, so the live worker is the only writer.
        from dds_web.lifespan import create_app_with_lifespan
        from fastapi.testclient import TestClient

        monkeypatch.setenv("DDS_SCAN_QUEUE", "0")
        app = create_app_with_lifespan(str(config_path))
        with TestClient(app) as client:
            login = client.post(
                "/login",
                data={"username": "admin", "password": "SecurePass1234!"},
                follow_redirects=False,
            )
            assert login.status_code in (303, 307), login.text
            response = client.get("/api/scan/status")
            assert response.status_code == 200, response.text
            assert response.json()["status"] == "completed"
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def test_scan_worker_handles_sigterm_while_idle(tmp_path: Path, monkeypatch) -> None:
    db_path = tmp_path / "worker_term.db"
    rd_dir = tmp_path / "rd_term"
    modules_dir = tmp_path / "modules_term"
    rd_dir.mkdir()
    modules_dir.mkdir()
    config_path = tmp_path / "config_term.json"
    config_path.write_text(
        json.dumps(
            {
                "dds": {
                    "db_path": str(db_path),
                    "rd_directory": str(rd_dir),
                    "modules_directory": str(modules_dir),
                    "host": "127.0.0.1",
                    "port": 8767,
                    "reference_data_path": str(Path("docs/default_references.json").resolve()),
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
                    "auto_login": {"enabled": False, "allowed_networks": [], "ip_user_map": {}},
                },
            }
        ),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path.cwd())
    process = subprocess.Popen(
        [sys.executable, "-m", "dds_web.bootstrap.scan_worker", "--config", str(config_path)],
        cwd=Path.cwd(),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        _wait_for_file(Path(f"{db_path}.scan_commands.sqlite"))
        process.terminate()
        code = process.wait(timeout=15)
        assert code == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_worker_uses_effective_db_path(tmp_path: Path, monkeypatch) -> None:
    original = tmp_path / "original.db"
    effective = tmp_path / "effective.db"
    rd_dir = tmp_path / "rd_effective"
    modules_dir = tmp_path / "modules_effective"
    rd_dir.mkdir()
    modules_dir.mkdir()
    config_path = tmp_path / "config_effective.json"
    config_path.write_text(
        json.dumps(
            {
                "dds": {
                    "db_path": str(original),
                    "rd_directory": str(rd_dir),
                    "modules_directory": str(modules_dir),
                    "host": "127.0.0.1",
                    "port": 8768,
                    "reference_data_path": str(Path("docs/default_references.json").resolve()),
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
                    "auto_login": {"enabled": False, "allowed_networks": [], "ip_user_map": {}},
                },
            }
        ),
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["PYTHONPATH"] = str(Path.cwd())
    env["DDS_EFFECTIVE_DB_PATH"] = str(effective)
    process = subprocess.Popen(
        [sys.executable, "-m", "dds_web.bootstrap.scan_worker", "--config", str(config_path)],
        cwd=Path.cwd(),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not effective.exists():
            time.sleep(0.2)
        assert effective.exists(), "worker did not use effective DB path"
        assert not original.exists(), "worker created the original DB path"
        time.sleep(1.0)
        process.terminate()
        assert process.wait(timeout=15) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
