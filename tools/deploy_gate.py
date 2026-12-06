"""Offline go/no-go gate before deploying a DDS release.

Usage:
    python tools/deploy_gate.py \
      --release dist/dds-1.1.96.zip \
      --sha256 <sha> \
      --db /path/dds_database.db \
      --expected-schema 31 \
      --backup-dir /path/backups

Read-only for the database; does not deploy or restart anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dds_core.infrastructure.database import CURRENT_SCHEMA_VERSION  # noqa: E402


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _check_release(
    path: Path, expected_sha: str, expected_sidecar_sha: str = ""
) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"release not found: {path}"]
    actual = _sha256(path)
    if expected_sha and actual != expected_sha:
        errors.append(f"release sha mismatch: expected {expected_sha}, got {actual}")
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if "release_manifest.json" not in names:
                errors.append("release_manifest.json missing")
                return errors
            try:
                manifest = json.loads(archive.read("release_manifest.json"))
            except (ValueError, UnicodeDecodeError):
                errors.append("release_manifest.json is invalid")
                return errors
            files = manifest.get("files") if isinstance(manifest, dict) else None
            if not isinstance(files, dict):
                errors.append("manifest has no files")
                return errors
            for name, item in files.items():
                if not isinstance(name, str) or ".." in Path(name).parts:
                    errors.append(f"unsafe manifest path: {name!r}")
                    continue
                if name not in names:
                    errors.append(f"manifest file missing from archive: {name}")
                    continue
                digest = hashlib.sha256(archive.read(name)).hexdigest()
                expected = str(item.get("sha256") if isinstance(item, dict) else "")
                if digest != expected:
                    errors.append(f"manifest sha mismatch: {name}")
            sidecar = "tools/dwg_extract/bin/dds-dwg-extract.exe"
            if sidecar not in names:
                errors.append("Windows sidecar missing")
            elif expected_sidecar_sha:
                actual = hashlib.sha256(archive.read(sidecar)).hexdigest()
                if actual != expected_sidecar_sha.lower():
                    errors.append("sidecar sha mismatch")
    except zipfile.BadZipFile:
        errors.append("release is not a valid zip")
    return errors


def _check_db(
    path: Path, expected_schema: int, *, skip_quick_check: bool = False
) -> tuple[list[str], dict]:
    errors: list[str] = []
    info: dict = {}
    if not path.is_file():
        return [f"database not found: {path}"], info
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        info["quick_check"] = (
            "skipped" if skip_quick_check else str(conn.execute("PRAGMA quick_check").fetchone()[0])
        )
        version = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
        info["schema_version"] = int(version[0] or 0) if version else 0
        info["documents"] = int(conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        info["size_bytes"] = path.stat().st_size
    finally:
        conn.close()
    if not skip_quick_check and info.get("quick_check") != "ok":
        errors.append(f"quick_check failed: {info.get('quick_check')}")
    if expected_schema and info.get("schema_version") != expected_schema:
        errors.append(
            f"schema mismatch: expected {expected_schema}, got {info.get('schema_version')}"
        )
    return errors, info


def _check_backup(db_path: Path, backup_dir: Path) -> tuple[list[str], dict]:
    errors: list[str] = []
    info: dict = {"backup_dir": str(backup_dir)}
    if not backup_dir.is_dir():
        return [f"backup dir missing: {backup_dir}"], info
    candidates = sorted(
        [
            p
            for p in backup_dir.iterdir()
            if p.is_file()
            and not p.name.endswith(".json")
            and (p.name.startswith("dds_backup_") or ".pre-v" in p.name)
        ],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    info["candidates"] = len(candidates)
    info["latest_backup"] = str(candidates[0]) if candidates else ""
    if not candidates:
        errors.append("no backup/checkpoint candidate")
    usage = shutil.disk_usage(backup_dir)
    info["free_bytes"] = usage.free
    required = db_path.stat().st_size * 2 + 128 * 1024 * 1024
    info["required_bytes"] = required
    if usage.free < required:
        errors.append(f"insufficient free space: need {required}, have {usage.free}")
    return errors, info


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DDS deployment gate")
    parser.add_argument("--release", required=True)
    parser.add_argument("--sha256", default="")
    parser.add_argument("--expected-sidecar-sha256", default="")
    parser.add_argument("--db", required=True)
    parser.add_argument("--expected-schema", type=int, default=CURRENT_SCHEMA_VERSION)
    parser.add_argument("--backup-dir", default="")
    parser.add_argument(
        "--skip-quick-check",
        action="store_true",
        help="skip full PRAGMA quick_check for very large online copies",
    )
    args = parser.parse_args(argv)

    release = Path(args.release).resolve()
    db = Path(args.db).resolve()
    backup_dir = Path(args.backup_dir).resolve() if args.backup_dir else db.parent / "backups"

    errors = _check_release(
        release, args.sha256, args.expected_sidecar_sha256
    )
    db_errors, db_info = _check_db(db, args.expected_schema, skip_quick_check=args.skip_quick_check)
    backup_errors, backup_info = _check_backup(db, backup_dir)
    errors.extend(db_errors)
    errors.extend(backup_errors)
    payload = {
        "ok": not errors,
        "release": str(release),
        "sha256": _sha256(release) if release.is_file() else "",
        "database": db_info,
        "backup": backup_info,
        "errors": errors,
        "target_version": CURRENT_SCHEMA_VERSION,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
