"""Версионированные релизы DDS: build, verify, stage, update, rollback."""

from __future__ import annotations

import json
import zipfile
from argparse import Namespace
from pathlib import Path

import pytest
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_web.bootstrap.release_manager import (
    ReleaseError,
    build_release,
    read_current,
    stage_release,
    switch_current,
    verify_archive,
)


def _source(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    (source / "dds_web").mkdir(parents=True)
    (source / "run.py").write_text("# dds\n", encoding="utf-8")
    (source / "dds_web" / "app.py").write_text("VERSION = 1\n", encoding="utf-8")
    (source / "config.json").write_text('{"secret": true}', encoding="utf-8")
    (source / "dds_base").mkdir()
    (source / "dds_base" / "x.db").write_bytes(b"db")
    (source / "dds_logs").mkdir()
    (source / "dds_logs" / "dds.log").write_text("log", encoding="utf-8")
    (source / ".venv").mkdir()
    (source / ".venv" / "python").write_text("x", encoding="utf-8")
    return source


def test_build_excludes_data_secrets_and_caches(tmp_path: Path) -> None:
    source = _source(tmp_path)
    result = build_release(source, tmp_path / "dist", "1.0.0")
    assert result["version"] == "1.0.0"
    assert Path(result["archive"]).is_file()
    manifest = verify_archive(result["archive"])
    assert "run.py" in manifest.files
    assert "dds_web/app.py" in manifest.files
    assert "config.json" not in manifest.files
    assert not any(name.startswith("dds_base/") for name in manifest.files)
    assert not any(name.startswith("dds_logs/") for name in manifest.files)
    assert not any(name.startswith(".venv/") for name in manifest.files)


def test_verify_rejects_tampered_archive(tmp_path: Path) -> None:
    source = _source(tmp_path)
    result = build_release(source, tmp_path / "dist", "1.0.0")
    archive = Path(result["archive"])
    archive.write_bytes(archive.read_bytes() + b"tamper")
    with pytest.raises(ReleaseError, match="SHA-256"):
        verify_archive(archive)


def test_stage_and_switch(tmp_path: Path) -> None:
    source = _source(tmp_path)
    result = build_release(source, tmp_path / "dist", "1.0.0")
    releases = tmp_path / "releases"
    staged = stage_release(result["archive"], releases)
    assert Path(staged["release"]).is_dir()
    assert (Path(staged["release"]) / "run.py").is_file()
    switch_current(releases, "1.0.0")
    assert read_current(releases) == "1.0.0"
    with pytest.raises(ReleaseError):
        stage_release(result["archive"], releases)


def test_update_and_rollback(tmp_path: Path) -> None:
    from tools.dds_release import command_rollback, command_update

    source = _source(tmp_path)
    dist = tmp_path / "dist"
    v1 = build_release(source, dist, "1.0.0")
    releases = tmp_path / "releases"
    stage_release(v1["archive"], releases)
    switch_current(releases, "1.0.0")

    # Новая версия с изменённым файлом.
    (source / "dds_web" / "app.py").write_text("VERSION = 2\n", encoding="utf-8")
    v2 = build_release(source, dist, "2.0.0")

    db = tmp_path / "dds_base" / "test.db"
    db.parent.mkdir()
    adapter = SQLiteAdapter(str(db))
    try:
        DatabaseManager(adapter).ensure_all()
    finally:
        adapter.close()
    rd = tmp_path / "rd"
    rd.mkdir()
    config = {
        "config_version": 1,
        "dds": {
            "rd_directory": str(rd),
            "db_path": str(db),
            "log_directory": str(tmp_path / "logs"),
            "backup_keep": 3,
        },
    }
    (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")

    update_args = Namespace(
        archive=v2["archive"],
        root=str(tmp_path),
        config="config.json",
        releases_dir="releases",
        backup_dir="",
        sha256="",
    )
    assert command_update(update_args) == 0
    assert read_current(releases) == "2.0.0"
    state = json.loads((tmp_path / "release-state.json").read_text(encoding="utf-8"))
    assert state["previous"] == "1.0.0"
    assert Path(state["backup"]).is_file()

    rollback_args = Namespace(
        root=str(tmp_path),
        config="config.json",
        releases_dir="releases",
    )
    assert command_rollback(rollback_args) == 0
    assert read_current(releases) == "1.0.0"
    assert json.loads((tmp_path / "release-state.json").read_text())["current"] == "1.0.0"


def test_zip_slip_manifest_is_rejected(tmp_path: Path) -> None:
    archive = tmp_path / "bad.zip"
    manifest = {
        "format": 1,
        "version": "1.0.0",
        "files": {"../escape.py": {"sha256": "0" * 64, "size_bytes": 0}},
    }
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("release_manifest.json", json.dumps(manifest))
    with pytest.raises(ReleaseError, match="Небезопасный путь"):
        verify_archive(archive)


def test_update_requires_stopped_instance(tmp_path: Path) -> None:
    from dds_web.bootstrap.leader_lease import InstanceLock
    from tools.dds_release import command_update

    source = _source(tmp_path)
    v = build_release(source, tmp_path / "dist", "1.0.0")
    db = tmp_path / "dds_base" / "test.db"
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
    lock = InstanceLock(f"{db}.instance.lock")
    assert lock.acquire()
    try:
        with pytest.raises(ReleaseError, match="DDS запущен"):
            command_update(
                Namespace(
                    archive=v["archive"],
                    root=str(tmp_path),
                    config="config.json",
                    releases_dir="releases",
                    backup_dir="",
                    sha256="",
                )
            )
    finally:
        lock.release()


def test_build_release_excludes_hidden_runtime_directories(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    (source / "run.py").write_text("print('ok')\n", encoding="utf-8")
    hidden = source / ".local-design"
    hidden.mkdir()
    (hidden / "database.db").write_bytes(b"secret")
    migration = source / ".migration-v30"
    migration.mkdir()
    (migration / "copy.db").write_bytes(b"secret")
    result = build_release(source, tmp_path / "dist", "1.0.0")
    with zipfile.ZipFile(result["archive"]) as archive:
        names = set(archive.namelist())
    assert "run.py" in names
    assert not any(name.startswith(".local-design/") for name in names)
    assert not any(name.startswith(".migration-v30/") for name in names)


def test_build_requires_clean_worktree_when_requested(tmp_path: Path) -> None:
    source = _source(tmp_path)
    with pytest.raises(ReleaseError, match="worktree dirty"):
        build_release(source, tmp_path / "dist", "1.0.0", require_clean=True)


def test_release_contains_only_runtime_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    for path in (
        "run.py",
        "requirements.txt",
        "config.json.example",
        "dds_core/app.py",
        "dds_web/static/app.js",
        "deploy/systemd/dds.service",
        "deploy/windows/install.ps1",
        "tools/dwg_extract/bin/dds-dwg-extract.exe",
        "tools/dds_backup_job.py",
        "docs/default_references.json",
    ):
        target = source / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("runtime\n", encoding="utf-8")
    for path in (
        "testdata/corpus.pdf",
        "tests/test_x.py",
        "docs/guide.md",
        "tools/dev_probe.py",
        "utils/excel2json.py",
        "schemas/dwg_scene.schema.json",
        "reports/audit.md",
        "README.md",
    ):
        target = source / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("not runtime\n", encoding="utf-8")

    result = build_release(source, tmp_path / "dist", "1.0.0")
    with zipfile.ZipFile(result["archive"]) as archive:
        names = set(archive.namelist())

    assert names == {
        "run.py",
        "requirements.txt",
        "config.json.example",
        "dds_core/app.py",
        "dds_web/static/app.js",
        "deploy/systemd/dds.service",
        "deploy/windows/install.ps1",
        "tools/dwg_extract/bin/dds-dwg-extract.exe",
        "tools/dds_backup_job.py",
        "docs/default_references.json",
        "release_manifest.json",
    }
