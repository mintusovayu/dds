"""Cutover: preflight, dry-run, execute и rollback."""

from __future__ import annotations

import json
import sys
from argparse import Namespace
from pathlib import Path

from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_web.bootstrap.release_manager import build_release, read_current
from tools.dds_cutover import command_execute, command_preflight


def _env(tmp_path: Path) -> tuple[Path, Path, str]:
    source = tmp_path / "source"
    source.mkdir()
    (source / "run.py").write_text("# dds\n", encoding="utf-8")
    (source / "dds_web").mkdir()
    (source / "dds_web" / "app.py").write_text("x", encoding="utf-8")
    archive = build_release(source, tmp_path / "dist", "1.0.0")
    sources = Path(archive["archive"])
    db = tmp_path / "dds_base" / "dds.db"
    db.parent.mkdir()
    adapter = SQLiteAdapter(str(db))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    rd = tmp_path / "rd"
    rd.mkdir()
    (tmp_path / "config.json").write_text(
        json.dumps(
            {
                "dds": {
                    "rd_directory": str(rd),
                    "db_path": str(db),
                    "log_directory": str(tmp_path / "logs"),
                }
            }
        ),
        encoding="utf-8",
    )
    return tmp_path, sources, "1.0.0"


def _args(tmp_path: Path, archive: Path, **overrides) -> Namespace:
    base = {
        "archive": str(archive),
        "root": str(tmp_path),
        "config": "config.json",
        "releases_dir": "releases",
        "backup_dir": "",
        "sha256": "",
        "stop_command": "",
        "start_command": "",
        "verify_url": "http://127.0.0.1:8000",
        "skip_verify": False,
        "dry_run": False,
        "yes": False,
        "rollback_on_failure": False,
        "stop_timeout": 60.0,
    }
    base.update(overrides)
    return Namespace(**base)


def test_cutover_preflight_and_dry_run(tmp_path: Path) -> None:
    root, archive, _version = _env(tmp_path)
    assert command_preflight(_args(root, archive)) == 0
    args = _args(root, archive, dry_run=True, yes=False)
    assert command_execute(args) == 0
    state = json.loads((root / "cutover-state.json").read_text(encoding="utf-8"))
    assert state["status"] == "dry-run"
    assert not (root / "releases").exists()


def test_cutover_execute_skip_verify(tmp_path: Path) -> None:
    root, archive, version = _env(tmp_path)
    command = f"{sys.executable} -c pass"
    args = _args(
        root,
        archive,
        yes=True,
        skip_verify=True,
        start_command=command,
        stop_command=command,
        verify_url="http://127.0.0.1:9",
        rollback_on_failure=False,
        stop_timeout=1.0,
    )
    assert command_execute(args) == 0
    assert read_current(root / "releases") == version
    state = json.loads((root / "cutover-state.json").read_text(encoding="utf-8"))
    assert state["status"] == "success"


def test_cutover_refuses_running_instance(tmp_path: Path) -> None:
    from dds_web.bootstrap.leader_lease import InstanceLock

    root, archive, _ = _env(tmp_path)
    db = next((root / "dds_base").glob("*.db"))
    lock = InstanceLock(f"{db}.instance.lock")
    assert lock.acquire()
    try:
        result = command_execute(
            _args(
                root,
                archive,
                yes=True,
                skip_verify=True,
            )
        )
        assert result == 1
        state = json.loads((root / "cutover-state.json").read_text(encoding="utf-8"))
        assert state["status"] == "failed"
    finally:
        lock.release()
