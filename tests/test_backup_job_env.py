"""Backup job accepts an off-host directory from the environment."""

from __future__ import annotations

from tools.dds_backup_job import build_parser


def test_backup_dir_env_is_used(monkeypatch) -> None:
    monkeypatch.setenv("DDS_BACKUP_DIR", "/mnt/offhost/dds")
    assert build_parser().parse_args([]).backup_dir == "/mnt/offhost/dds"


def test_explicit_backup_dir_wins(monkeypatch) -> None:
    monkeypatch.setenv("DDS_BACKUP_DIR", "/mnt/offhost/dds")
    args = build_parser().parse_args(["--backup-dir", "/srv/backups"])
    assert args.backup_dir == "/srv/backups"
