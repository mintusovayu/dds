"""Cutover DDS: preflight → stop → update → start → verify.

Service manager остаётся внешним: команды stop/start передаются
аргументами. Инструмент не делает shell-инъекций.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dds_web.bootstrap.config_contract import load_and_validate_config  # noqa: E402
from dds_web.bootstrap.leader_lease import InstanceLock  # noqa: E402
from dds_web.bootstrap.release_manager import verify_archive  # noqa: E402
from tools.dds_release import (  # noqa: E402
    _read_state as read_release_state,
)
from tools.dds_release import (  # noqa: E402
    command_rollback,
    command_update,
)


def _state_path(root: Path) -> Path:
    return root / "cutover-state.json"


def _write_state(root: Path, state: dict[str, Any]) -> None:
    path = _state_path(root)
    temp = root / f".cutover-state-{os.getpid()}.tmp"
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def _config(root: Path, config_path: str) -> dict[str, Any]:
    path = Path(config_path)
    if not path.is_absolute():
        path = root / path
    check = load_and_validate_config(str(path), require_rd=True, check_paths=True)
    if not check.ok:
        raise RuntimeError("config preflight: " + "; ".join(check.errors))
    return check.resolved["dds"]


def _lock_available(db_path: str) -> bool:
    if not db_path or db_path == ":memory:":
        return True
    lock = InstanceLock(f"{db_path}.instance.lock")
    acquired = lock.acquire()
    if acquired:
        lock.release()
    return acquired


def _run_command(command: str) -> None:
    argv = shlex.split(command)
    if not argv:
        raise RuntimeError("Пустая команда")
    subprocess.run(argv, check=True, text=True)


def _verify(base_url: str, timeout: float = 10.0) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for path in ("/api/healthz", "/api/readyz"):
        url = base_url.rstrip("/") + path
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                result[path] = {
                    "status": response.status,
                    "body": response.read().decode("utf-8", "replace"),
                }
        except urllib.error.HTTPError as exc:
            result[path] = {"status": exc.code, "error": exc.read().decode("utf-8", "replace")}
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            result[path] = {"status": 0, "error": str(exc)}
    result["ok"] = (
        result.get("/api/healthz", {}).get("status") == 200
        and result.get("/api/readyz", {}).get("status") == 200
    )
    return result


def preflight(args: argparse.Namespace) -> dict[str, Any]:
    root = Path(args.root).resolve()
    manifest = verify_archive(args.archive, getattr(args, "sha256", ""))
    dds = _config(root, args.config)
    db_path = str(dds.get("db_path") or "")
    available = _lock_available(db_path)
    warnings: list[str] = []
    if not Path(db_path).is_file():
        raise RuntimeError(f"БД не найдена: {db_path}")
    if not available:
        warnings.append("DDS сейчас запущен; для cutover нужен stop-command")
    latest = read_release_state(root)
    return {
        "root": str(root),
        "version": manifest.version,
        "archive": str(args.archive),
        "db_path": db_path,
        "instance_stopped": available,
        "warnings": warnings,
        "release_state": latest,
    }


def command_preflight(args: argparse.Namespace) -> int:
    try:
        result = preflight(args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def command_execute(args: argparse.Namespace) -> int:
    root = Path(args.root).resolve()
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    state: dict[str, Any] = {"status": "started", "started_at": started}
    try:
        check = preflight(args)
        state["preflight"] = check
        if args.dry_run:
            state["status"] = "dry-run"
            _write_state(root, state)
            print(json.dumps(state, ensure_ascii=False, indent=2))
            return 0
        if not args.yes:
            raise RuntimeError("Для execute нужен --yes")
        if not check["instance_stopped"]:
            if not args.stop_command:
                raise RuntimeError("DDS запущен; укажите --stop-command")
            _run_command(args.stop_command)
            deadline = time.monotonic() + args.stop_timeout
            while time.monotonic() < deadline:
                if _lock_available(check["db_path"]):
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("instance lock не освободился после stop")
        update_args = argparse.Namespace(
            archive=args.archive,
            root=args.root,
            config=args.config,
            releases_dir=args.releases_dir,
            backup_dir=args.backup_dir,
            sha256=args.sha256,
        )
        command_update(update_args)
        state["status"] = "updated"
        if args.start_command:
            _run_command(args.start_command)
            state["status"] = "started"
        if not args.skip_verify:
            verify_result = _verify(args.verify_url)
            state["verify"] = verify_result
            if not verify_result["ok"]:
                raise RuntimeError("verify не прошёл")
        state["status"] = "success"
        state["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        _write_state(root, state)
        print(json.dumps(state, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        state["status"] = "failed"
        state["error"] = str(exc)
        state["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        _write_state(root, state)
        print(f"ERROR: {exc}", file=sys.stderr)
        if args.rollback_on_failure:
            try:
                # The failed candidate may still be running. Rollback needs
                # a free instance lock; stop it explicitly first.
                if args.stop_command:
                    _run_command(args.stop_command)
                    deadline = time.monotonic() + args.stop_timeout
                    while time.monotonic() < deadline:
                        if _lock_available(check.get("db_path", "")):
                            break
                        time.sleep(0.5)
                command_rollback(
                    argparse.Namespace(
                        root=args.root,
                        config=args.config,
                        releases_dir=args.releases_dir,
                    )
                )
                if args.start_command:
                    _run_command(args.start_command)
                state["rollback"] = "done"
            except Exception as rollback_exc:
                state["rollback"] = f"failed: {rollback_exc}"
            _write_state(root, state)
        return 1


def command_verify(args: argparse.Namespace) -> int:
    result = _verify(args.verify_url, timeout=args.timeout)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DDS cutover")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("archive")
        p.add_argument("--root", default=str(ROOT))
        p.add_argument("--config", default="config.json")
        p.add_argument("--sha256", default="")
        p.add_argument("--releases-dir", default="releases")
        p.add_argument("--backup-dir", default="")

    p = sub.add_parser("preflight")
    common(p)
    p.set_defaults(func=command_preflight)

    e = sub.add_parser("execute")
    common(e)
    e.add_argument("--stop-command", default="")
    e.add_argument("--start-command", default="")
    e.add_argument("--verify-url", default="http://127.0.0.1:8000")
    e.add_argument("--skip-verify", action="store_true")
    e.add_argument("--dry-run", action="store_true")
    e.add_argument("--yes", action="store_true")
    e.add_argument("--rollback-on-failure", action="store_true")
    e.add_argument("--stop-timeout", type=float, default=60.0)
    e.set_defaults(func=command_execute)

    v = sub.add_parser("verify")
    v.add_argument("--verify-url", default="http://127.0.0.1:8000")
    v.add_argument("--timeout", type=float, default=10.0)
    v.set_defaults(func=command_verify)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
