"""CLI управления версионированными релизами DDS.

Команды не запускают и не останавливают сервис: перед update/rollback
DDS должен быть остановлен менеджером сервиса. Наличие instance lock
проверяется отдельно.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dds_core.domain.config import APP_VERSION  # noqa: E402
from dds_web.bootstrap.config_contract import load_and_validate_config  # noqa: E402
from dds_web.bootstrap.leader_lease import InstanceLock  # noqa: E402
from dds_web.bootstrap.release_manager import (  # noqa: E402
    ReleaseError,
    build_release,
    list_releases,
    read_current,
    stage_release,
    switch_current,
    verify_archive,
)


def _state_path(root: Path) -> Path:
    return root / "release-state.json"


def _read_state(root: Path) -> dict[str, Any]:
    path = _state_path(root)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ReleaseError(f"Состояние релизов повреждено: {path}") from exc
    return data if isinstance(data, dict) else {}


def _write_state(root: Path, state: dict[str, Any]) -> None:
    path = _state_path(root)
    temp = root / f".release-state-{os.getpid()}.tmp"
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _config(root: Path, config_path: str) -> tuple[dict[str, Any], dict[str, Any], str]:
    path = Path(config_path)
    if not path.is_absolute():
        path = root / path
    check = load_and_validate_config(str(path), require_rd=True, check_paths=True)
    if not check.ok:
        raise ReleaseError("config не прошёл preflight: " + "; ".join(check.errors))
    dds = check.resolved.get("dds", {})
    if not isinstance(dds, dict):
        raise ReleaseError("config.dds должен быть объектом")
    return check.resolved, dds, str(path)


def _acquire_update_lock(dds: dict[str, Any]) -> InstanceLock:
    db_path = str(dds.get("db_path") or "")
    if not db_path or db_path == ":memory:":
        raise ReleaseError("db_path не задан или :memory:; update невозможен")
    lock = InstanceLock(f"{db_path}.instance.lock")
    if not lock.acquire():
        raise ReleaseError(
            f"DDS запущен (lock {db_path}.instance.lock). Остановите сервис перед update/rollback."
        )
    return lock


def _backup(dds: dict[str, Any], backup_dir: str) -> dict[str, Any]:
    from dds_core.infrastructure.database_backup import create_compressed_backup

    db_path = str(dds.get("db_path") or "")
    if not Path(db_path).is_file():
        raise ReleaseError(f"БД не найдена: {db_path}")
    directory = Path(backup_dir) if backup_dir else Path(db_path).resolve().parent / "backups"
    keep = int(dds.get("backup_keep") or 0)
    return create_compressed_backup(str(db_path), str(directory), keep=keep)


def command_build(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    if args.version != APP_VERSION:
        raise ReleaseError(
            f"release version {args.version!r} does not match APP_VERSION {APP_VERSION!r}"
        )
    result = build_release(
        root,
        args.output,
        args.version,
        require_clean=not args.allow_dirty,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def command_verify(args: argparse.Namespace) -> int:
    manifest = verify_archive(args.archive, args.sha256)
    print(
        json.dumps(
            {
                "ok": True,
                "version": manifest.version,
                "files": len(manifest.files),
                "created_at": manifest.created_at,
                "manifest_sha256": manifest.manifest_sha256,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def command_stage(args: argparse.Namespace) -> int:
    result = stage_release(args.archive, args.releases_dir, expected_sha256=args.sha256)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def command_switch(args: argparse.Namespace) -> int:
    current = switch_current(args.releases_dir, args.version)
    print(json.dumps({"switched": current, "version": args.version}, ensure_ascii=False))
    return 0


def command_status(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    print(
        json.dumps(
            {
                "root": str(root),
                "releases": list_releases(args.releases_dir),
                "current": read_current(args.releases_dir),
                "state": _read_state(root),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def command_update(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    releases_dir = Path(args.releases_dir)
    if not releases_dir.is_absolute():
        releases_dir = root / releases_dir
    manifest = verify_archive(args.archive, args.sha256)
    _, dds, _ = _config(root, args.config)
    lock = _acquire_update_lock(dds)
    try:
        previous = read_current(releases_dir)
        staged = stage_release(
            args.archive,
            releases_dir,
            expected_sha256=args.sha256,
        )
        backup = _backup(dds, args.backup_dir)
        switch_current(releases_dir, manifest.version)
        state = {
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "previous": previous,
            "current": manifest.version,
            "backup": backup.get("backup"),
            "archive": staged["archive"] if "archive" in staged else str(args.archive),
            "sha256": manifest.manifest_sha256,
        }
        _write_state(root, state)
        print(json.dumps({"ok": True, **state}, ensure_ascii=False, indent=2))
        return 0
    finally:
        lock.release()


def command_rollback(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    releases_dir = Path(args.releases_dir)
    if not releases_dir.is_absolute():
        releases_dir = root / releases_dir
    state = _read_state(root)
    previous = str(state.get("previous") or "")
    backup = str(state.get("backup") or "")
    current = str(state.get("current") or "")
    if not previous:
        raise ReleaseError("Нет previous-релиза для rollback")
    if not backup or not Path(backup).is_file():
        raise ReleaseError("Нет backup для rollback")
    _, dds, _ = _config(root, args.config)
    lock = _acquire_update_lock(dds)
    try:
        switch_current(releases_dir, previous)
        try:
            from dds_core.infrastructure.database_recovery import restore_from_backup

            restored = restore_from_backup(str(dds["db_path"]), backup)
        except Exception:
            if current:
                switch_current(releases_dir, current)
            raise
        state.update(
            {
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "rolled_back_from": current,
                "current": previous,
                "previous": "",
            }
        )
        _write_state(root, state)
        print(
            json.dumps(
                {"ok": True, "version": previous, "restore": restored},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    finally:
        lock.release()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DDS release manager")
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build")
    build.add_argument("--root", default=str(ROOT))
    build.add_argument(
        "--version",
        default=APP_VERSION,
        help="release version; defaults to dds_core.domain.config.APP_VERSION",
    )
    build.add_argument("--output", default="dist")
    build.add_argument(
        "--allow-dirty",
        action="store_true",
        help="allow building from a dirty git worktree (recorded in manifest)",
    )
    build.set_defaults(func=command_build)

    verify = sub.add_parser("verify")
    verify.add_argument("archive")
    verify.add_argument("--sha256", default="")
    verify.set_defaults(func=command_verify)

    stage = sub.add_parser("stage")
    stage.add_argument("archive")
    stage.add_argument("--releases-dir", required=True)
    stage.add_argument("--sha256", default="")
    stage.set_defaults(func=command_stage)

    switch = sub.add_parser("switch")
    switch.add_argument("--releases-dir", required=True)
    switch.add_argument("--version", required=True)
    switch.set_defaults(func=command_switch)

    status = sub.add_parser("status")
    status.add_argument("--root", default=str(ROOT))
    status.add_argument("--releases-dir", default="releases")
    status.set_defaults(func=command_status)

    update = sub.add_parser("update")
    update.add_argument("archive")
    update.add_argument("--root", default=str(ROOT))
    update.add_argument("--config", default="config.json")
    update.add_argument("--releases-dir", default="releases")
    update.add_argument("--backup-dir", default="")
    update.add_argument("--sha256", default="")
    update.set_defaults(func=command_update)

    rollback = sub.add_parser("rollback")
    rollback.add_argument("--root", default=str(ROOT))
    rollback.add_argument("--config", default="config.json")
    rollback.add_argument("--releases-dir", default="releases")
    rollback.set_defaults(func=command_rollback)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (ReleaseError, OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
